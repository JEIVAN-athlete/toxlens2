"""Drug identity resolution."""
from __future__ import annotations

import pytest

from app.services.drug_normalization.resolver import (
    annotate_form,
    check_distinct,
    looks_like_smiles,
)


@pytest.mark.parametrize(
    "text,expected",
    [
        ("CCO", True),
        ("CC(=O)Oc1ccccc1C(=O)O", True),
        ("warfarin", False),
        ("ibuprofen", False),
        ("metformin hydrochloride", False),
        ("Paracetamol", False),
    ],
)
def test_name_and_smiles_inputs_are_distinguished(text, expected):
    """A name must not be parsed as a structure: 'NO' is not nitric oxide here."""
    assert looks_like_smiles(text) is expected


def test_salt_suffix_is_recognised_and_recorded():
    form = annotate_form("metoprolol tartrate")
    assert form.base_name == "metoprolol"
    assert form.salt_or_hydrate == "tartrate"
    assert form.is_qualified
    assert any("tartrate" in note for note in form.notes)


def test_plain_name_carries_no_form_qualifier():
    form = annotate_form("ibuprofen")
    assert form.base_name == "ibuprofen"
    assert form.salt_or_hydrate is None
    assert not form.is_qualified


@pytest.mark.asyncio
async def test_known_ingredient_resolves_offline(resolver):
    """Resolution must work with every external source unreachable."""
    result = await resolver.resolve("warfarin")
    assert result.resolved
    assert result.preferred_name == "Warfarin"
    assert result.canonical_smiles
    assert result.inchikey and len(result.inchikey) == 27
    assert result.molecular_formula


@pytest.mark.asyncio
async def test_unknown_name_is_refused_not_guessed(resolver):
    """An unresolvable name must fail loudly rather than return a near match."""
    from app.core.errors import DrugNotResolvedError

    with pytest.raises(DrugNotResolvedError) as exc:
        await resolver.resolve("zzzzz-not-a-drug")
    # The error has to be actionable: it names the query and suggests a remedy.
    assert "zzzzz-not-a-drug" in str(exc.value)
    assert "SMILES" in str(exc.value)


@pytest.mark.asyncio
async def test_smiles_input_resolves_to_a_structure(resolver):
    result = await resolver.resolve("CC(=O)Oc1ccccc1C(=O)O")
    assert result.canonical_smiles == "CC(=O)Oc1ccccc1C(=O)O"
    assert result.inchikey


@pytest.mark.asyncio
async def test_identical_ingredients_are_refused(resolver):
    a = await resolver.resolve("warfarin")
    b = await resolver.resolve("warfarin")
    conflict = check_distinct(a, b)
    assert conflict is not None


@pytest.mark.asyncio
async def test_distinct_ingredients_pass(resolver):
    a = await resolver.resolve("warfarin")
    b = await resolver.resolve("ibuprofen")
    assert check_distinct(a, b) is None


@pytest.mark.asyncio
async def test_salt_form_of_the_same_moiety_is_refused(resolver):
    """Two salts of one active moiety are not a combination of two ingredients."""
    a = await resolver.resolve("CC(=O)Oc1ccccc1C(=O)O")
    b = await resolver.resolve("[Na+].CC(=O)Oc1ccccc1C(=O)[O-]")
    conflict = check_distinct(a, b)
    assert conflict is not None
    assert "skeleton" in conflict.lower() or "salt" in conflict.lower()


def test_suggestions_are_offline_and_prefix_matched(resolver):
    hits = resolver.suggest("warf")
    assert hits
    assert any(h["name"].lower().startswith("warfarin") for h in hits)
