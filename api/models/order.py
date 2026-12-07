# We use custom seeded UUID generation during testing
import json
import uuid

from decimal import Decimal
from decouple import config
from django.conf import settings
from django.contrib.auth.models import User
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models.signals import pre_delete
from django.dispatch import receiver
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from api.tasks import send_notification

if config("TESTING", cast=bool, default=False):
    import random
    import string

    random.seed(1)
    chars = string.ascii_lowercase + string.digits

    def custom_uuid():
        return uuid.uuid5(uuid.NAMESPACE_DNS, "".join(random.choices(chars, k=20)))

else:
    custom_uuid = uuid.uuid4


class Order(models.Model):
    class Types(models.IntegerChoices):
        BUY = 0, _("BUY")
        SELL = 1, _("SELL")

    class Status(models.IntegerChoices):
        WFB = 0, _("Waiting for maker bond")
        PUB = 1, _("Public")
        PAU = 2, _("Paused")
        TAK = 3, _("Waiting for taker bond")
        UCA = 4, _("Cancelled")
        EXP = 5, _("Expired")
        WF2 = 6, _("Waiting for trade collateral and buyer invoice")
        WFE = 7, _("Waiting only for seller trade collateral")
        WFI = 8, _("Waiting only for buyer invoice")
        CHA = 9, _("Sending fiat - In chatroom")
        FSE = 10, _("Fiat sent - In chatroom")
        DIS = 11, _("In dispute")
        CCA = 12, _("Collaboratively cancelled")
        PAY = 13, _("Sending satoshis to buyer")
        SUC = 14, _("Successful trade")
        FAI = 15, _("Failed lightning network routing")
        WFR = 16, _("Wait for dispute resolution")
        MLD = 17, _("Maker lost dispute")
        TLD = 18, _("Taker lost dispute")

    class ExpiryReasons(models.IntegerChoices):
        NTAKEN = 0, _("Expired not taken")
        NMBOND = 1, _("Maker bond not locked")
        NESCRO = 2, _("Escrow not locked")
        NINVOI = 3, _("Invoice not submitted")
        NESINV = 4, _("Neither escrow locked or invoice submitted")

    # order info
    reference = models.UUIDField(default=custom_uuid, editable=False, verbose_name=_("Reference"))
    status = models.PositiveSmallIntegerField(
        choices=Status.choices, null=False, default=Status.WFB, verbose_name=_("Status")
    )
    created_at = models.DateTimeField(default=timezone.now, verbose_name=_("Created at"))
    expires_at = models.DateTimeField(verbose_name=_("Expires at"))
    expiry_reason = models.PositiveSmallIntegerField(
        choices=ExpiryReasons.choices, null=True, blank=True, default=None, verbose_name=_("Expiry reason")
    )

    # order details
    type = models.PositiveSmallIntegerField(choices=Types.choices, null=False, verbose_name=_("Type"))
    currency = models.ForeignKey("api.Currency", null=True, on_delete=models.SET_NULL, verbose_name=_("Currency"))
    amount = models.DecimalField(max_digits=18, decimal_places=8, null=True, blank=True, verbose_name=_("Amount"))
    has_range = models.BooleanField(default=False, null=False, blank=False, verbose_name=_("Has range"))
    min_amount = models.DecimalField(
        max_digits=18, decimal_places=8, null=True, blank=True, verbose_name=_("Min amount")
    )
    max_amount = models.DecimalField(
        max_digits=18, decimal_places=8, null=True, blank=True, verbose_name=_("Max amount")
    )
    payment_method = models.CharField(
        max_length=70, null=False, default="not specified", blank=True, verbose_name=_("Payment method")
    )
    # order pricing method. A explicit amount of sats, or a relative premium above/below market.
    is_explicit = models.BooleanField(default=False, null=False, verbose_name=_("Is explicit"))
    # marked to market
    premium = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=0,
        null=True,
        validators=[MinValueValidator(Decimal(-100)), MaxValueValidator(Decimal(999))],
        blank=True,
        verbose_name=_("Premium"),
    )
    # explicit
    satoshis = models.PositiveBigIntegerField(
        null=True,
        validators=[
            MinValueValidator(settings.MIN_TRADE),
            MaxValueValidator(settings.MAX_TRADE),
        ],
        blank=True,
        verbose_name=_("Satoshis"),
    )
    # optionally makers can choose the public order duration length (seconds)
    public_duration = models.PositiveBigIntegerField(
        default=60 * 60 * settings.DEFAULT_PUBLIC_ORDER_DURATION - 1,
        null=False,
        validators=[
            MinValueValidator(
                60 * 60 * settings.MIN_PUBLIC_ORDER_DURATION
            ),  # Min is 10 minutes
            MaxValueValidator(
                60 * 60 * settings.MAX_PUBLIC_ORDER_DURATION
            ),  # Max is 24 Hours
        ],
        blank=False,
    )

    # optionally makers can choose the escrow lock / invoice submission step length (seconds)
    escrow_duration = models.PositiveBigIntegerField(
        default=60 * settings.INVOICE_AND_ESCROW_DURATION - 1,
        null=False,
        validators=[
            MinValueValidator(60 * 30),  # Min is 30 minutes
            MaxValueValidator(60 * 60 * 10),  # Max is 10 Hours
        ],
        blank=False,
    )

    # optionally makers can choose the fidelity bond size of the maker and taker (%)
    bond_size = models.DecimalField(
        max_digits=4,
        decimal_places=2,
        default=settings.DEFAULT_BOND_SIZE,
        null=False,
        validators=[
            MinValueValidator(Decimal(settings.MIN_BOND_SIZE)),  # 2  %
            MaxValueValidator(Decimal(settings.MAX_BOND_SIZE)),  # 15 %
        ],
        blank=False,
    )

    # optionally makers can choose a coordinate for F2F
    latitude = models.DecimalField(
        max_digits=8,
        decimal_places=6,
        null=True,
        validators=[
            MinValueValidator(Decimal(-90)),
            MaxValueValidator(Decimal(90)),
        ],
        blank=True,
    )
    longitude = models.DecimalField(
        max_digits=9,
        decimal_places=6,
        null=True,
        validators=[
            MinValueValidator(Decimal(-180)),
            MaxValueValidator(Decimal(180)),
        ],
        blank=True,
    )

    # optionally makers can set a password for the order to be taken
    password = models.TextField(
        max_length=2000,
        null=True,
        default=None,
        blank=True,
    )

    # optionally makers can set a description to give more details about the contract terms
    description = models.TextField(
        max_length=240,
        null=True,
        default=None,
        blank=True,
        verbose_name=_("Description"),
    )

    # how many sats at creation and at last check (relevant for marked to market)
    t0_satoshis = models.PositiveBigIntegerField(
        null=True,
        validators=[
            MinValueValidator(settings.MIN_TRADE),
            MaxValueValidator(settings.MAX_TRADE),
        ],
        blank=True,
    )  # sats at creation
    last_satoshis = models.PositiveBigIntegerField(
        null=True,
        validators=[MinValueValidator(0), MaxValueValidator(settings.MAX_TRADE * 2)],
        blank=True,
    )  # sats last time checked. Weird if 2* trade max...
    # timestamp of last_satoshis
    last_satoshis_time = models.DateTimeField(null=True, default=None, blank=True)
    # time the fiat exchange is confirmed and Sats released to buyer
    contract_finalization_time = models.DateTimeField(
        null=True, default=None, blank=True
    )
    # order participants
    maker = models.ForeignKey(
        User, related_name="maker", on_delete=models.SET_NULL, null=True, default=None, verbose_name=_("Maker")
    )  # unique = True, a maker can only make one order
    taker = models.ForeignKey(
        User,
        related_name="taker",
        on_delete=models.SET_NULL,
        null=True,
        default=None,
        blank=True,
        verbose_name=_("Taker"),
    )  # unique = True, a taker can only take one order

    # When collaborative cancel is needed and one partner has cancelled.
    maker_asked_cancel = models.BooleanField(default=False, null=False)
    taker_asked_cancel = models.BooleanField(default=False, null=False)

    is_fiat_sent = models.BooleanField(default=False, null=False, verbose_name=_("Is fiat sent"))
    reverted_fiat_sent = models.BooleanField(default=False, null=False)

    # F2F (Face-to-Face Cash) protection fields
    is_f2f = models.BooleanField(
        default=False, null=False, help_text="Cash / Face-to-Face physical handover order"
    )
    f2f_release_secret_hash = models.CharField(
        max_length=64,
        null=True,
        default=None,
        blank=True,
        help_text="SHA-256 hash of buyer's 6-digit release PIN",
    )
    f2f_arrived_maker = models.BooleanField(default=False, null=False)
    f2f_arrived_taker = models.BooleanField(default=False, null=False)
    f2f_arrived_maker_time = models.DateTimeField(null=True, default=None, blank=True)
    f2f_arrived_taker_time = models.DateTimeField(null=True, default=None, blank=True)
    f2f_pin_attempts = models.PositiveSmallIntegerField(default=0, null=False)
    f2f_offline_receipt = models.TextField(
        blank=True,
        default="",
        help_text="Cryptographically signed coordinator receipt for offline verification",
    )

    # in dispute
    is_disputed = models.BooleanField(default=False, null=False, verbose_name=_("Is disputed"))
    maker_statement = models.TextField(
        max_length=50_000, null=True, default=None, blank=True, verbose_name=_("Maker statement")
    )
    taker_statement = models.TextField(
        max_length=50_000, null=True, default=None, blank=True, verbose_name=_("Taker statement")
    )

    # LNpayments
    # Order collateral
    maker_bond = models.OneToOneField(
        "api.LNPayment",
        related_name="order_made",
        on_delete=models.SET_NULL,
        null=True,
        default=None,
        blank=True,
        verbose_name=_("Maker bond"),
    )
    taker_bond = models.OneToOneField(
        "api.LNPayment",
        related_name="order_taken",
        on_delete=models.SET_NULL,
        null=True,
        default=None,
        blank=True,
        verbose_name=_("Taker bond"),
    )
    trade_escrow = models.OneToOneField(
        "api.LNPayment",
        related_name="order_escrow",
        on_delete=models.SET_NULL,
        null=True,
        default=None,
        blank=True,
        verbose_name=_("Trade escrow"),
    )
    # is buyer payout a LN invoice (false) or on chain address (true)
    is_swap = models.BooleanField(default=False, null=False)
    # buyer payment LN invoice
    payout = models.OneToOneField(
        "api.LNPayment",
        related_name="order_paid_LN",
        on_delete=models.SET_NULL,
        null=True,
        default=None,
        blank=True,
        verbose_name=_("Payout"),
    )
    # buyer payment address
    payout_tx = models.OneToOneField(
        "api.OnchainPayment",
        related_name="order_paid_TX",
        on_delete=models.SET_NULL,
        null=True,
        default=None,
        blank=True,
        verbose_name=_("Payout tx"),
    )

    # coordinator proceeds (sats revenue for this order)
    proceeds = models.PositiveBigIntegerField(
        default=0,
        null=True,
        validators=[MinValueValidator(0)],
        blank=True,
        verbose_name=_("Proceeds"),
    )

    # ratings
    maker_rated = models.BooleanField(default=False, null=False)
    taker_rated = models.BooleanField(default=False, null=False)
    maker_platform_rated = models.BooleanField(default=False, null=False)
    taker_platform_rated = models.BooleanField(default=False, null=False)

    logs = models.TextField(
        max_length=80_000,
        null=True,
        default="[]",
        blank=True,
        editable=False,
    )

    class Meta:
        verbose_name = _("Order")
        verbose_name_plural = _("Orders")

    def __str__(self):
        if self.has_range and self.amount is None:
            amt = str(float(self.min_amount)) + "-" + str(float(self.max_amount))
        else:
            amt = float(self.amount)
        return f"{_('Order')} {self.id}: {self.Types(self.type).label} BTC {_('for')} {amt} {self.currency}"

    def t_to_expire(self, status):
        t_to_expire = {
            0: config(
                "EXP_MAKER_BOND_INVOICE", cast=int, default=300
            ),  # 'Waiting for maker bond'
            1: self.public_duration,  # 'Public'
            2: 0,  # 'Deleted'
            3: config(
                "EXP_TAKER_BOND_INVOICE", cast=int, default=150
            ),  # 'Waiting for taker bond'
            4: 0,  # 'Cancelled'
            5: 0,  # 'Expired'
            6: int(
                self.escrow_duration
            ),  # 'Waiting for trade collateral and buyer invoice'
            7: int(self.escrow_duration),  # 'Waiting only for seller trade collateral'
            8: int(self.escrow_duration),  # 'Waiting only for buyer invoice'
            9: 60
            * 60
            * settings.FIAT_EXCHANGE_DURATION,  # 'Sending fiat - In chatroom'
            10: 60 * 60 * settings.FIAT_EXCHANGE_DURATION,  # 'Fiat sent - In chatroom'
            11: 1 * 24 * 60 * 60,  # 'In dispute'
            12: 0,  # 'Collaboratively cancelled'
            13: 100 * 24 * 60 * 60,  # 'Sending satoshis to buyer'
            14: 100 * 24 * 60 * 60,  # 'Successful trade'
            15: 100 * 24 * 60 * 60,  # 'Failed lightning network routing'
            16: 100 * 24 * 60 * 60,  # 'Wait for dispute resolution'
            17: 100 * 24 * 60 * 60,  # 'Maker lost dispute'
            18: 100 * 24 * 60 * 60,  # 'Taker lost dispute'
        }

        return t_to_expire[status]

    def log(self, event="empty event", level="INFO"):
        if config("DISABLE_ORDER_LOGS", cast=bool, default=True):
            return
        try:
            try:
                entries = json.loads(self.logs)
            except (json.JSONDecodeError, TypeError):
                entries = []
            entries.append(
                {
                    "timestamp": timezone.now().replace(microsecond=0).isoformat(),
                    "level": level,
                    "event": str(event),
                }
            )
            self.logs = json.dumps(entries)
            self.save(update_fields=["logs"])
        except Exception:
            pass

    def update_status(self, new_status):
        old_status = self.status
        self.status = new_status
        self.save(update_fields=["status"])

        self.log_status_transition(old_status, new_status)

        if new_status == Order.Status.CHA and self.check_is_f2f():
            try:
                from api.f2f_security import F2FSecurityService
                F2FSecurityService.setup_f2f_order(self)
            except Exception:
                pass

        if new_status == Order.Status.FAI:
            send_notification.delay(order_id=self.id, message="lightning_failed")

    def transition_status(self, new_status, from_statuses):
        """
        Atomically transition the order to `new_status` only if its current
        database status is one of `from_statuses`.

        Returns True if the transition happened, False otherwise.
        The in-memory `self.status` is kept in sync on success.
        """
        updated = Order.objects.filter(
            pk=self.pk,
            status__in=from_statuses,
        ).update(status=new_status)

        if updated == 1:
            old_status = self.status
            self.status = new_status
            self.log_status_transition(old_status, new_status)

            if new_status == Order.Status.CHA and self.check_is_f2f():
                try:
                    from api.f2f_security import F2FSecurityService
                    F2FSecurityService.setup_f2f_order(self)
                except Exception:
                    pass

            return True

        return False

    @property
    def buyer(self):
        return self.maker if self.type == self.Types.BUY else self.taker

    @property
    def seller(self):
        return self.taker if self.type == self.Types.BUY else self.maker

    def check_is_f2f(self) -> bool:
        """Determines if the order represents an in-person physical cash trade."""
        if self.is_f2f:
            return True
        if self.latitude is not None or self.longitude is not None:
            return True
        pm = (self.payment_method or "").lower()
        f2f_keywords = ["cash", "f2f", "наличные", "face to face", "in person", "cash-in"]
        return any(k in pm for k in f2f_keywords)

    def log_status_transition(self, old_status, new_status):
        if old_status != new_status:
            self.log(
                f"Order state went from {old_status}: *{Order.Status(old_status).label}* to {new_status}: *{Order.Status(new_status).label}*"
            )


@receiver(pre_delete, sender=Order)
def delete_lnpayment_at_order_deletion(sender, instance, **kwargs):
    to_delete = (
        instance.maker_bond,
        instance.payout,
        instance.taker_bond,
        instance.trade_escrow,
    )

    for lnpayment in to_delete:
        try:
            lnpayment.delete()
        except Exception:
            pass
