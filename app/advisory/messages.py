MESSAGES = {
    "bis": {
        "RISE": "Gipaabot nga motaas ang presyo sa sunod nga semana. Mahimong mohulat una sa pagbaligya.",
        "FALL": "Gipaabot nga mokunhod ang presyo. Mas maayo nga ibaligya na karon.",
        "STABLE": "Gipaabot nga motaas ang presyo sa sunod nga semana. Mahimong mohulat una sa pagbaligya.",
        # TODO: review by Bisaya language reviewer
        "VOLATILE": "Pagbantay: dili kaayo kasaligan ang forecast karon tungod kay dako ang pagbag-o sa presyo.",
    },
    "en": {
        "RISE": "The price is expected to rise next week. It may be better to wait before selling.",
        "FALL": "The price is expected to fall. It may be better to sell now.",
        "STABLE": "The price is expected to remain similar. You may sell or wait.",
        "VOLATILE": "Caution: the forecast is less reliable because prices changed greatly.",
    },
}


def get_message(code, language="bis"):
    return MESSAGES.get(language, MESSAGES["bis"]).get(code, "")
