"""Status contradictions shared by MultiMoney purchases and transfers."""

UNSAFE_STATUS = (
    r"rechaz|declin|deneg|revers|revert|extorn|contracargo|anul|cancel|devuelt|devol|"
    r"reembols|pendiente|fallid|negad|diferid|programad|suspend|reintegro|refund|"
    r"inv[aá]lid|incomplet|en proceso|en espera|estado\s*:|sin aprobar|"
    r"\b(?:no|sin)\s*(?:se\b|autoriz|aprob|realiz|fue\b|proces|exit|complet|efectu|aplic|acredit)"
)
