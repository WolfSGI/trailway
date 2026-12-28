import operator
import pytest
from trailway import Trail


merges = pytest.mark.parametrize("merge", (operator.or_, operator.ior))


class Is:
    def __init__(self, expected):
        self.expected = expected

    def __eq__(self, other):
        return self.expected == other.expected

    def matches(self, value):
        return value == self.expected


class Folder:
    def __init__(self, name):
        self.name = name


class SubFolder(Folder):
    pass


def factory(name):
    def get(source, parent) -> Folder:
        return Folder(name)
    return get


def trail_with(name, start=object, path="/x", **options):
    trail = Trail()
    trail.register(start, path, **options)(factory(name))
    return trail


def name_of(trail, start=None, extra=None):
    return trail.resolve(start or object(), "/x", extra=extra)[0].name


@pytest.mark.parametrize("options", (
    {}, {"priority": 1}, {"requirements": {"kind": Is("a")}}))
def test_conflict_when_registering(options):
    trail = trail_with("first", **options)
    with pytest.raises(ValueError, match="'/x' already has .* priority"):
        trail.register(object, "/x", **options)(factory("second"))
    assert name_of(trail, extra={"kind": "a"}) == "first"
    # Neither is it a step of the graph.
    assert trail._steps == {object: [("/x", Folder)]}


@merges
@pytest.mark.parametrize("options", (
    {}, {"priority": 1}, {"requirements": {"kind": Is("a")}}))
def test_conflict_when_merging(merge, options):
    trail = Trail()
    other = trail_with("other", path="/other")
    other |= trail_with("second", **options)
    trail |= trail_with("first", **options)
    with pytest.raises(ValueError, match="'/x' already has"):
        merge(trail, other)
    # Nothing was merged, not even what comes before the conflict.
    assert list(trail[object]) == ["/x"]
    assert trail._steps == {object: [("/x", Folder)]}


@merges
def test_a_refusal_of_autorouting_changes_nothing(merge):
    """The same path, with another name for its variable."""
    trail = trail_with("first", path="/{a}")
    other = trail_with("other", Folder) | trail_with("second", path="/{b}")
    with pytest.raises(ValueError, match="matches the same requests"):
        merge(trail, other)
    assert list(trail) == [object]
    assert list(trail[object]) == ["/{a}"]


@merges
def test_the_same_factory_is_refused_too(merge):
    trail = trail_with("first")
    with pytest.raises(ValueError, match="already has"):
        merge(trail, trail)


@merges
def test_priority_wins_in_any_order(merge):
    for names in (("low", "high"), ("high", "low")):
        merged = merge(*(
            trail_with(name, priority=int(name == "high")) for name in names))
        assert name_of(merged) == "high"


@merges
def test_other_requirements(merge):
    merged = merge(
        trail_with("a", requirements={"kind": Is("a")}),
        trail_with("b", requirements={"kind": Is("b")}))
    assert name_of(merged, extra={"kind": "a"}) == "a"
    assert name_of(merged, extra={"kind": "b"}) == "b"


@merges
def test_a_child_has_its_own(merge):
    merged = merge(trail_with("parent", Folder), trail_with("sub", SubFolder))
    assert name_of(merged, Folder("")) == "parent"
    assert name_of(merged, SubFolder("")) == "sub"
