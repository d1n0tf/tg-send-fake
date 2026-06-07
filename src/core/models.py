# pyright: reportIncompatibleVariableOverride=false
from __future__ import annotations

from decimal import Decimal

from tortoise import Tortoise, fields
from tortoise.fields.relational import (
    ForeignKeyNullableRelation,
    ForeignKeyRelation,
    OneToOneRelation,
    ReverseRelation,
)
from tortoise.models import Model


class User(Model):
    id = fields.IntField(pk=True)
    tg_user_id = fields.BigIntField(unique=True)

    wallet: OneToOneRelation["Wallet"]
    created_checks: ReverseRelation["Check"]
    claimed_checks: ReverseRelation["Check"]
    check_activations: ReverseRelation["CheckActivation"]
    
    class Meta:
        table = "users"


class Wallet(Model):
    id = fields.BigIntField(pk=True)

    user: ForeignKeyRelation[User] = fields.OneToOneField(
        "models.User",
        related_name="wallet",
        on_delete=fields.CASCADE,
    )

    created_at = fields.DatetimeField(auto_now_add=True)

    balances: ReverseRelation["WalletBalance"]
    transactions: ReverseRelation["WalletTransaction"]

    class Meta:
        table = "wallets"


class Currency(Model):
    id = fields.BigIntField(pk=True)

    code = fields.CharField(max_length=16, unique=True)
    name = fields.CharField(max_length=64)

    decimals = fields.SmallIntField(default=8)

    symbol = fields.CharField(
        max_length=8,
        null=True,
    )

    balances: ReverseRelation["WalletBalance"]
    transactions: ReverseRelation["WalletTransaction"]
    checks: ReverseRelation["Check"]

    class Meta:
        table = "currencies"

    def __str__(self) -> str:
        return self.code


class WalletBalance(Model):
    id = fields.BigIntField(pk=True)

    wallet: ForeignKeyRelation[Wallet] = fields.ForeignKeyField(
        "models.Wallet",
        related_name="balances",
        on_delete=fields.CASCADE,
    )

    currency: ForeignKeyRelation[Currency] = fields.ForeignKeyField(
        "models.Currency",
        related_name="balances",
        on_delete=fields.CASCADE,
    )

    amount = fields.DecimalField(
        max_digits=38,
        decimal_places=18,
        default=Decimal("0"),
    )

    updated_at = fields.DatetimeField(auto_now=True)

    class Meta:
        table = "wallet_balances"

        unique_together = (("wallet", "currency"),)

        indexes = [
            ("wallet", "currency"),
        ]


class WalletTransaction(Model):
    id = fields.BigIntField(pk=True)

    wallet: ForeignKeyRelation[Wallet] = fields.ForeignKeyField(
        "models.Wallet",
        related_name="transactions",
        on_delete=fields.CASCADE,
    )

    currency: ForeignKeyRelation[Currency] = fields.ForeignKeyField(
        "models.Currency",
        related_name="transactions",
        on_delete=fields.CASCADE,
    )

    # + topup, - withdrawal
    amount = fields.DecimalField(
        max_digits=38,
        decimal_places=18,
    )

    reason = fields.CharField(
        max_length=128,
        null=True,
    )

    created_at = fields.DatetimeField(auto_now_add=True)

    class Meta:
        table = "wallet_transactions"

        indexes = [
            ("wallet", "currency"),
            ("created_at",),
        ]


class Check(Model):
    id = fields.BigIntField(pk=True)

    token = fields.CharField(max_length=32, unique=True)

    creator: ForeignKeyRelation[User] = fields.ForeignKeyField(
        "models.User",
        related_name="created_checks",
        on_delete=fields.CASCADE,
    )

    claimer: ForeignKeyNullableRelation[User] = fields.ForeignKeyField(
        "models.User",
        related_name="claimed_checks",
        on_delete=fields.SET_NULL,
        null=True,
    )

    currency: ForeignKeyRelation[Currency] = fields.ForeignKeyField(
        "models.Currency",
        related_name="checks",
        on_delete=fields.CASCADE,
    )

    amount = fields.DecimalField(
        max_digits=38,
        decimal_places=18,
    )

    activations = fields.IntField(default=1)
    activations_left = fields.IntField(default=1)

    comment = fields.CharField(
        max_length=256,
        null=True,
    )
    description = fields.CharField(max_length=256, null=True)
    pinned_tg_user_id = fields.BigIntField(null=True)
    image_file_id = fields.CharField(max_length=256, null=True)

    created_at = fields.DatetimeField(auto_now_add=True)
    claimed_at = fields.DatetimeField(null=True)

    claims: ReverseRelation["CheckActivation"]

    class Meta:
        table = "checks"

        indexes = [
            ("token",),
            ("creator",),
            ("claimer",),
            ("created_at",),
        ]


class CheckActivation(Model):
    id = fields.BigIntField(pk=True)

    check: ForeignKeyRelation[Check] = fields.ForeignKeyField(
        "models.Check",
        related_name="claims",
        on_delete=fields.CASCADE,
    )

    user: ForeignKeyRelation[User] = fields.ForeignKeyField(
        "models.User",
        related_name="check_activations",
        on_delete=fields.CASCADE,
    )

    created_at = fields.DatetimeField(auto_now_add=True)

    class Meta:
        table = "check_activations"

        unique_together = (("check", "user"),)

        indexes = [
            ("check",),
            ("user",),
        ]


async def init() -> None:
    await Tortoise.generate_schemas()
