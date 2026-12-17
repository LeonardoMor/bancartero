from bancartero.banks import Bank
from bancartero.banks.notices import notice

from . import card

BANK = Bank(
    domains=frozenset({"promerica.fi.cr"}),
    name="Promerica",
    senders=frozenset(("info@promerica.fi.cr",)),
    templates=(
        card.TEMPLATE,
        notice(
            "promerica",
            "info@promerica.fi.cr",
            "login",
            "Notificación de inicio de sesión",
            "inicio de sesion se ha realizado exitosamente|dispositivo:|realizado en: promerica movil|fecha/hora:",
            can_ignore=True,
            latin1_subject=True,
        ),
    ),
)
