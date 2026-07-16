# Python tests for generated guards

from ds_guard import Row, phi_guard, coppa_guard, gdpr_guard, contains_phi


def test_phi_guard_ssn():
    row = Row(phi=["123-45-6789"])
    assert phi_guard(row)


def test_phi_guard_labeled_ssn():
    row = Row(phi=["SSN: 123-45-6789"])
    assert phi_guard(row)


def test_coppa_guard():
    row = Row(age=12)
    assert coppa_guard(row)


def test_gdpr_guard():
    row = Row(gdpr_special=["health"])
    assert gdpr_guard(row)


def test_clean_row():
    row = Row(age=25)
    assert not phi_guard(row)
    assert not coppa_guard(row)
    assert not gdpr_guard(row)


def test_contains_phi_raw_ssn():
    assert contains_phi("123-45-6789")
