"""core/client_presence.py — B-145: show documents only for clients in the vault.

Every read-side view (Income Tax e-Proceedings, GST Proceedings, View Challans
and the Litigation hub that reuses the first two) builds its list from the
download folders on disk and only *enriches* a folder with the vault record.
Nothing restricted the list to the vault, so a client whose folder survived a
delete — quarantine switched off, the move failed, folders copied in from
another machine, a restore from backup, or a record whose PAN changed later —
kept showing notices, orders and challans that had been downloaded while the
client existed.

The rule here is one line: a client folder counts only while the client it is
keyed by is in the vault. Adding the client back restores the files, unchanged
— nothing here touches the disk.

The module is pure: no Qt, no disk, no vault import. Callers pass the plain
list returned by ``VaultManager.get_all_assessees()`` to
:func:`identities_from_clients` and keep the resulting :class:`VaultIdentities`
for the duration of one refresh.
"""

from __future__ import annotations

from dataclasses import dataclass, field

__all__ = [
    "normalise",
    "VaultIdentities",
    "identities_from_clients",
    "has_client",
]

#: Client fields that can name a client folder. ``tan`` is accepted for a
#: vault that stores the deductor's TAN on its own; today it falls back to the
#: TDS login in :func:`_identity_values`.
_IDENTITY_FIELDS = ("pan", "gst_username", "tds_username", "tan")


def normalise(value) -> str:
    """Upper-case, space-trimmed identity text; ``""`` for ``None``."""
    if value is None:
        return ""
    return str(value).strip().upper()


@dataclass(frozen=True)
class VaultIdentities:
    """The identities of every client currently in the vault.

    ``keys`` is what the folder scans compare against; :attr:`present` is
    ``False`` only when there is no client at all (an empty vault), which the
    callers use to skip the filter work.
    """

    keys: frozenset = field(default_factory=frozenset)

    @property
    def present(self) -> bool:
        return bool(self.keys)

    def __contains__(self, key) -> bool:
        return normalise(key) in self.keys


_EMPTY = VaultIdentities()


def _identity_values(client: dict) -> list:
    """Every identity one vault record may be keyed by, normalised.

    A TDS/TCS deductor has no PAN: the challan folder is named after the TDS
    login (``{TAN or user id}-{name}``), so ``tds_username`` is an identity
    too. Two clients sharing one login is refused by the vault
    (``_login_owner``), so no key ever points at two clients.
    """
    values = []
    for key in _IDENTITY_FIELDS:
        value = normalise(client.get(key))
        if value and value not in values:
            values.append(value)
    return values


def identities_from_clients(clients) -> VaultIdentities:
    """Build :class:`VaultIdentities` from vault client dicts.

    Accepts the list ``get_all_assessees()`` returns (or a ``{identity: name}``
    mapping such as the challan viewer's). Entries that are not dicts and
    blank identities are skipped.
    """
    if not clients:
        return _EMPTY
    if isinstance(clients, dict):
        values = list(clients.values())
    else:
        values = list(clients)
    keys = set()
    for client in values:
        if not isinstance(client, dict):
            continue
        keys.update(_identity_values(client))
    return VaultIdentities(keys=frozenset(keys))


def has_client(identities, key) -> bool:
    """True when a folder/identity key belongs to a client in the vault.

    ``identities`` may be a :class:`VaultIdentities`, any container of keys, or
    ``None``. When no identities are supplied at all (``None``) nothing is
    filtered — the callers pass ``None`` only where no client list exists.
    """
    if identities is None:
        return True
    target = normalise(key)
    if not target:
        return False
    if isinstance(identities, VaultIdentities):
        return target in identities.keys
    return target in {normalise(item) for item in identities}
