import base64
import hashlib

from cryptography.fernet import Fernet
from django.conf import settings
from django.contrib.auth.models import User
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.template.defaultfilters import truncatechars
from django.utils.translation import gettext_lazy as _


def _get_preimage_cipher():
    raw_key = getattr(settings, "PREIMAGE_ENCRYPTION_KEY", None)
    if not raw_key:
        raw_key = settings.SECRET_KEY
    key = base64.urlsafe_b64encode(hashlib.sha256(raw_key.encode("utf-8")).digest())
    return Fernet(key)


def _encrypt_preimage(val: str) -> str:
    if not val or not isinstance(val, str) or val.startswith("enc:"):
        return val
    token = _get_preimage_cipher().encrypt(val.encode("utf-8")).decode("utf-8")
    return f"enc:{token}"


def _decrypt_preimage(val: str) -> str:
    if not val or not isinstance(val, str) or not val.startswith("enc:"):
        return val
    try:
        return _get_preimage_cipher().decrypt(val[4:].encode("utf-8")).decode("utf-8")
    except Exception:
        return val


class EncryptedPreimageField(models.CharField):
    """CharField that transparently encrypts preimages before writing to DB and decrypts when reading."""

    def from_db_value(self, value, expression, connection):
        return _decrypt_preimage(value)

    def to_python(self, value):
        if value is None:
            return value
        return _decrypt_preimage(value)

    def get_prep_value(self, value):
        value = super().get_prep_value(value)
        return _encrypt_preimage(value)


class LNPayment(models.Model):
    class Types(models.IntegerChoices):
        NORM = 0, _("Regular invoice")
        HOLD = 1, _("hold invoice")
        KEYS = 2, _("Keysend")

    class Concepts(models.IntegerChoices):
        MAKEBOND = 0, _("Maker bond")
        TAKEBOND = 1, _("Taker bond")
        TRESCROW = 2, _("Trade escrow")
        PAYBUYER = 3, _("Payment to buyer")
        WITHREWA = 4, _("Withdraw rewards")
        DEVDONAT = 5, _("Devfund donation")
        COMDONAT = 6, _("Community donation")

    class Status(models.IntegerChoices):
        INVGEN = 0, _("Generated")
        LOCKED = 1, _("Locked")
        SETLED = 2, _("Settled")
        RETNED = 3, _("Returned")
        CANCEL = 4, _("Cancelled")
        EXPIRE = 5, _("Expired")
        VALIDI = 6, _("Valid")
        FLIGHT = 7, _("In flight")
        SUCCED = 8, _("Succeeded")
        FAILRO = 9, _("Routing failed")

    class FailureReason(models.IntegerChoices):
        NOTYETF = 0, _("Payment isn't failed (yet)")
        TIMEOUT = (
            1,
            _("There are more routes to try, but the payment timeout was exceeded."),
        )
        NOROUTE = (
            2,
            _("All possible routes were tried and failed permanently. Or there were no routes to the destination at all."),
        )
        NONRECO = 3, _("A non-recoverable error has occurred.")
        INCORRE = (
            4,
            _("Payment details are incorrect (unknown hash, invalid amount or invalid final CLTV delta)."),
        )
        NOBALAN = 5, _("Insufficient unlocked balance in RoboSats' node.")

    # payment use details
    type = models.PositiveSmallIntegerField(
        choices=Types.choices, null=False, default=Types.HOLD, verbose_name=_("Type")
    )
    concept = models.PositiveSmallIntegerField(
        choices=Concepts.choices, null=False, default=Concepts.MAKEBOND, verbose_name=_("Concept")
    )
    status = models.PositiveSmallIntegerField(
        choices=Status.choices, null=False, default=Status.INVGEN, verbose_name=_("Status")
    )
    failure_reason = models.PositiveSmallIntegerField(
        choices=FailureReason.choices, null=True, default=None, verbose_name=_("Failure reason")
    )

    # payment info
    payment_hash = models.CharField(
        max_length=100, unique=True, default=None, blank=True, primary_key=True, verbose_name=_("Payment hash")
    )
    invoice = models.CharField(
        max_length=1200, unique=True, null=True, default=None, blank=True, verbose_name=_("Invoice")
    )  # Some invoices with lots of routing hints might be long
    preimage = EncryptedPreimageField(
        max_length=255, unique=True, null=True, default=None, blank=True, verbose_name=_("Preimage")
    )
    description = models.CharField(
        max_length=500, unique=False, null=True, default=None, blank=True, verbose_name=_("Description")
    )
    num_satoshis = models.PositiveBigIntegerField(
        validators=[
            MinValueValidator(100),
            MaxValueValidator(1.5 * settings.MAX_TRADE),
        ],
        verbose_name=_("Num satoshis"),
    )
    # Routing budget in PPM
    routing_budget_ppm = models.PositiveBigIntegerField(
        default=0,
        null=False,
        validators=[
            MinValueValidator(0),
            MaxValueValidator(100_000),
        ],
        verbose_name=_("Routing budget ppm"),
    )
    # Routing budget in Sats. Only for reporting summaries.
    routing_budget_sats = models.DecimalField(
        max_digits=10, decimal_places=3, default=0, null=False, blank=False, verbose_name=_("Routing budget sats")
    )
    # Fee in sats with mSats decimals fee_msat
    fee = models.DecimalField(
        max_digits=10, decimal_places=3, default=0, null=False, blank=False
    )
    created_at = models.DateTimeField()
    expires_at = models.DateTimeField()
    cltv_expiry = models.PositiveSmallIntegerField(null=True, default=None, blank=True)
    expiry_height = models.PositiveBigIntegerField(null=True, default=None, blank=True)

    # routing
    routing_attempts = models.PositiveSmallIntegerField(null=False, default=0)
    last_routing_time = models.DateTimeField(null=True, default=None, blank=True)
    in_flight = models.BooleanField(default=False, null=False, blank=False)
    # When a slashed bond's reward was credited. Set once, by a conditional update,
    # so a bond is never rewarded twice (see Logics.add_slashed_rewards).
    rewarded_at = models.DateTimeField(null=True, default=None, blank=True)
    # involved parties
    sender = models.ForeignKey(
        User, related_name="sender", on_delete=models.SET_NULL, null=True, default=None
    )
    receiver = models.ForeignKey(
        User,
        related_name="receiver",
        on_delete=models.SET_NULL,
        null=True,
        default=None,
    )
    order_donated = models.ForeignKey(
        "api.Order",
        related_name="order_donated",
        null=True,
        on_delete=models.SET_NULL,
        default=None,
        blank=True,
    )

    def __str__(self):
        return f"LN-{str(self.payment_hash)[:8]}: {self.Concepts(self.concept).label} - {self.Status(self.status).label}"

    class Meta:
        verbose_name = _("Lightning payment")
        verbose_name_plural = _("Lightning payments")

    @property
    def hash(self):
        # Payment hash is the primary key of LNpayments
        # However it is too long for the admin panel.
        # We created a truncated property for display 'hash'
        return truncatechars(self.payment_hash, 10)
