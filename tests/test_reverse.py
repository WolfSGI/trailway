import operator
import pytest
import typing as t
from trailway import Trail


class Root: ...
class Content: ...
class Folder(Content): ...
class Document(Content): ...
class Report(Document): ...


def factory(cls):
    """A factory that announces a class, or anything else."""
    def get(source, parent, **variables):
        return cls()
    get.__annotations__["return"] = cls
    return get


@pytest.fixture
def trail():
    trail = Trail()
    trail.register(Root, "/folders/{folder}")(factory(Folder))
    trail.register(Folder, "/documents/{document}")(factory(Document))
    return trail


def test_no_path(trail):
    with pytest.raises(LookupError, match="No path found"):
        trail.reverse(Root, Document)


def test_the_fewest_steps(trail):
    assert trail.reverse(Document, Root) == (
        "/folders/{folder}/documents/{document}")
    trail.register(Root, "/any/{document}")(factory(Document))
    trail.register(Root, "/late/{document}")(factory(Document))
    assert trail.reverse(Document, Root) == "/any/{document}"
    assert trail.reverse(Document, Folder) == "/documents/{document}"


def test_the_closest_parent(trail):
    trail.register(object, "/object/{uid}")(factory(Report))
    trail.register(Content, "/content/{uid}")(factory(Report))
    assert trail.reverse(Report, Folder) == "/content/{uid}"
    trail.register(Folder, "/folder/{uid}")(factory(Report))
    assert trail.reverse(Report, Folder) == "/folder/{uid}"
    assert trail.reverse(Report, Document) == "/content/{uid}"


def test_a_child_of_the_announced_class(trail):
    assert trail.reverse(Report, Folder) == "/documents/{document}"
    # What announces the class itself is preferred, even if it is further.
    trail.register(Document, "/reports/{report}")(factory(Report))
    assert trail.reverse(Report, Folder) == (
        "/documents/{document}/reports/{report}")
    # A parent of the announced class is something else.
    with pytest.raises(LookupError, match="No path found"):
        trail.reverse(Content, Root)


@pytest.mark.parametrize("annotation", (
    Folder | Document, Folder | Document | None, t.Union[Document, Folder],
    t.Optional[t.Union[Folder, Document]]))
def test_a_union(annotation):
    trail = Trail()
    trail.register(Root, "/{uid}")(factory(annotation))
    trail.register(Folder, "/reports/{report}")(factory(Report))
    assert trail.reverse(Folder, Root) == "/{uid}"
    assert trail.reverse(Document, Root) == "/{uid}"
    assert trail.reverse(Report, Root) == "/{uid}/reports/{report}"


def test_annotations_as_text():
    def get_text(source, parent, *, uid) -> "Folder | Document": ...
    def get_unknown(source, parent, *, uid) -> "Unknown": ...  # noqa: F821

    trail = Trail()
    trail.register(Root, "/{uid}")(get_text)
    assert trail.reverse(Document, Root) == "/{uid}"
    with pytest.raises(NameError, match="Unknown"):
        trail.register(Root, "/unknown/{uid}")(get_unknown)
    # Nothing was registered.
    assert list(trail[Root]) == ["/{uid}"]


def test_the_annotation_is_required():
    def get(source, parent): ...

    trail = Trail()
    with pytest.raises(TypeError, match="return type"):
        trail.register(Root, "/x")(get)
    assert not trail


def test_a_cycle(trail):
    trail.register(Content, "/parts/{part}")(factory(Content))
    trail.register(Folder, "/folders/{sub}")(factory(Folder))
    assert trail.reverse(Folder, Folder) == "/folders/{sub}"
    assert trail.reverse(Content, Document) == "/parts/{part}"


def test_get_route_follows_the_registrations(trail):
    route = trail.get_route(Document, Root)
    assert trail.get_route(Document, Root) is route
    trail.register(Root, "/any/{document}")(factory(Document))
    assert trail.get_route(Document, Root).url == "/any/{document}"


@pytest.mark.parametrize("merge", (operator.or_, operator.ior))
def test_merging(trail, merge):
    other = Trail()
    other.register(Root, "/any/{document}")(factory(Document))
    route, other_route = (
        each.get_route(Document, Root) for each in (trail, other))

    merged = merge(trail, other)
    assert (merged is trail) is (merge is operator.ior)
    assert merged.get_route(Document, Root).url == "/any/{document}"
    assert isinstance(merged.resolve(Root(), "/any/1")[0], Document)
    assert (trail.get_route(Document, Root) is route) is (
        merged is not trail)

    # The operands and the result have nothing in common.
    merged.register(Folder, "/reports/{report}")(factory(Report))
    assert other.get_route(Document, Root) is other_route
    with pytest.raises(LookupError):
        other.get_route(Report, Folder)


def test_the_class_is_kept_by_a_merge(trail):
    class Custom(Trail):
        pass

    assert type(Custom() | trail) is Custom
