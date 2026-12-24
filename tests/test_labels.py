from stillstands import labels as L


def test_negative_labels_are_never_overruled():
    for lab in ["per incuriam", "held per incuriam", "held not correct law", "not approved", "Not approved"]:
        assert L.category(lab) == L.NEGATIVE


def test_overruled_family():
    assert L.category("Overruled") == L.OVERRULED
    assert L.category("held overruled") == L.OVERRULED
    assert L.category("partially overruled") == L.PARTLY_OVERRULED
    assert L.category("overruled to an extent") == L.PARTLY_OVERRULED


def test_qualifier_and_typos():
    assert L.category("held not good law (insofar as the requirement of a notified order)") == L.NEGATIVE
    assert L.canonical("dsitinguished") == "distinguished"
    assert L.category("need not be overruled") == L.NEUTRAL
    assert L.category("recalled") == L.NEGATIVE


def test_unknown_label_needs_a_person():
    assert L.category("something new") == L.CAUTION
