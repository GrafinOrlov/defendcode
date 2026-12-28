import pytest

from app.services.lab_content import LABS
from app.services.lab_engine import grade


@pytest.mark.parametrize('slug', LABS)
def test_reference(slug):
    lab = LABS[slug]

    assert all(
        item['passed']
        for item in grade(lab, lab.reference)
    )


@pytest.mark.parametrize('slug', LABS)
def test_starter(slug):
    lab = LABS[slug]
    results = grade(lab, lab.starter)

    assert all(
        item['passed']
        for item in results
        if item['group'] == 'functional'
    )

    assert any(
        not item['passed']
        for item in results
        if item['group'] == 'security'
    )


@pytest.mark.parametrize('source', [
    'import os\ndef solve(text):\n    return text',
    'def solve(text):\n    return text.__class__',
    'def solve(text):\n    return open(text)',
    'def solve(text):\n    return text * 100000',
    'def solve(text):\n    return [x for x in text]',
    'def solve(text):\n    return escape_html(escape_html(text))',
    'def solve(text):\n    while True: pass',
    'def solve(text):\n    return (',
])
def test_forbidden(source):
    results = grade(LABS['xss'], source)

    assert results[0]['group'] == 'syntax'
    assert not results[0]['passed']


def test_empty_or_constant_cannot_pass():
    lab = LABS['access-control']

    for value in ('True', 'False'):
        source = (
            'def solve(authenticated, role, user_id, owner_id):\n'
            f'    return {value}'
        )

        assert not all(
            item['passed']
            for item in grade(lab, source)
        )
