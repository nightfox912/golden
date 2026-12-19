"""Amounts in text, the number check on translations, and money formatting."""
from golden.messages import compose, numbers
from golden.money import pct, to_cents, usd
from golden.numbers import parse_amounts


def amounts(t):
    return [a.cents for a in parse_amounts(t)]


def test_spanish_and_english_number_words():
    assert amounts("debo dos mil cien dólares y el anestesiólogo pide tres mil cien") == [210000, 310000]
    assert amounts("dos mil ochenta y nueve dólares") == [208900]
    assert amounts("quinientos cuarenta y cinco") == [54500]
    assert amounts("two thousand eighty-nine dollars") == [208900]
    assert amounts("one hundred twelve") == [11200]


def test_digits_in_any_language():
    assert amounts("我每个月买胰岛素都要付75美元") == [7500]
    assert amounts("phải trả 3754 đô la") == [375400]
    assert amounts("me cobraron $1,104.50 de más") == [110450]


def test_a_lone_article_is_not_an_amount():
    assert amounts("un hospital y una factura") == []


def test_translation_number_check_ignores_grouping_but_not_value():
    en = "You can ask for $1,104.00 back; they may collect only $196.00 of $3,100.00."
    assert numbers(en) == numbers("Puede pedir 1.104,00 $; solo pueden cobrar 196 $ de 3.100 $.")
    assert numbers(en) != numbers("Puede pedir 1.104,00 $; solo pueden cobrar 169 $ de 3.100 $.")
    assert numbers("$100") != numbers("$1")


def test_money():
    assert usd(110400) == "$1,104.00" and usd(1840) == "$18.40" and usd(-500) == "-$5.00"
    assert to_cents("$2,100.00") == 210000 and to_cents("(45.00)") == -4500 and to_cents("18.4") == 1840
    assert to_cents("12 and 14") is None
    assert pct(61000, 20) == 12200 and pct(5, 50) == 3      # half up to the cent


def test_offline_messages_are_never_ready_to_send():
    m = compose("family", "Your share is $122.00.", "es")
    assert m.status == "offline_draft" and m.hold_reasons
