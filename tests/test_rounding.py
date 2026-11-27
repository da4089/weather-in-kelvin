import pytest


@pytest.mark.parametrize('value, expected', [
    (280.0, 280),
    (280.24, 280),
    (280.25, 280.5),
    (280.74, 280.5),
    (280.75, 281),
    (280.99, 281),
])
def test_rounds_to_half_kelvin(app, value, expected):
    container = {'temp': value}
    app.round_temp(container, 'temp')
    assert container['temp'] == expected


def test_missing_value_left_alone(app):
    container = {}
    app.round_temp(container, 'temp')
    assert container == {}
