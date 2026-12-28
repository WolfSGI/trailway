import pytest
from trailway import Located, NotFound, Trail, paths


@pytest.mark.parametrize("path, expected", (
    ("/", [("/", "")]),
    ("", [("/", "")]),
    ("/a", [("/a", "")]),
    ("/a/b/c", [("/a/b/c", ""), ("/a/b", "/c"), ("/a", "/b/c")]),
    ("/é//b/", [("/é/b", ""), ("/é", "/b")]),
    ("a/./b", [("/a/b", ""), ("/a", "/b")]),
))
def test_paths(path, expected):
    assert list(paths(path)) == expected


class Is:
    def __init__(self, expected):
        self.expected = expected

    def matches(self, value):
        return value == self.expected


class Root:
    pass


class Item:
    def __init__(self, *found):
        self.found = found


class SubItem(Item):
    pass


@pytest.fixture
def trail():
    trail = Trail()

    @trail.register(Root, "/items/{uid}")
    def get_item(source, root, *, uid) -> Item:
        return SubItem(source, uid) if uid != "none" else None

    return trail


def test_the_source_is_given_to_each_factory(trail):
    @trail.register(Item, "/parts/{uid}")
    def get_part(source, item, *, uid) -> Item:
        return Item(source, item.found, uid)

    source = object()
    part, rest = trail.resolve(Root(), "/items/1/parts/2", source)
    assert part.found == (source, (source, "1"), "2")
    assert rest == ""


def test_the_longest_path_is_used(trail):
    trail.register(Root, "/items/{uid}/parts/{part}")(
        factory("long"))
    trail.register(Item, "/parts/{part}")(factory("short"))
    found, _ = trail.resolve(Root(), "/items/1/parts/2")
    assert found.found == ("long",)


def factory(name):
    def get(source, parent, **variables) -> Item:
        return Item(name)
    return get


def test_factories_of_the_parent_classes(trail):
    """The closest class first, but only for a path of the same length."""
    trail.register(object, "/x")(factory("object"))
    trail.register(Item, "/x")(factory("item"))
    trail.register(object, "/x/y")(factory("longer"))
    assert trail.resolve(Root(), "/x")[0].found == ("object",)
    assert trail.resolve(Root(), "/items/1/x")[0].found == ("item",)
    assert trail.resolve(Root(), "/items/1/x/y")[0].found == ("longer",)


@pytest.mark.parametrize("path, message", (
    ("/unknown", "/unknown"),
    ("/items/none", "/items/none"),
    ("/items/none/x", "/items/none"),
    ("/items/1/x", "/x"),
))
def test_not_found(trail, path, message):
    with pytest.raises(NotFound) as error:
        trail.resolve(Root(), path)
    assert error.value.args == (message,)


def test_an_error_of_a_factory_is_not_hidden(trail):
    @trail.register(Root, "/wrong")
    def get_wrong(source, root) -> Item:
        return {}["wrong"]

    with pytest.raises(KeyError):
        trail.resolve(Root(), "/wrong")


def test_partial(trail):
    root = Root()
    found, rest = trail.resolve(root, "/items/1/a/b", partial=True)
    assert (found.found, rest) == ((None, "1"), "/a/b")
    assert trail.resolve(root, "/a", partial=True) == (root, "/a")
    # A factory that finds nothing is not a path that is left to others.
    with pytest.raises(NotFound):
        trail.resolve(root, "/items/none/a", partial=True)


def test_located(trail):
    trail.register(Item, "/parts/{part}")(factory("part"))
    root = Root()
    part, _ = trail.resolve(root, "/items/1/parts/2")
    item = part.__parent__
    assert (part.__path__, item.__path__) == ("/items/1/parts/2", "/items/1")
    assert type(item) is Located
    assert item.__parent__ is root
    assert vars(item.__wrapped__) == {"found": (None, "1")}


def test_located_same_object_twice():
    item = Item()
    first = Located(item, parent="a", path="/a", id="a")
    second = Located(item, parent="b", path="/b")
    assert (first.__parent__, first.__path__, first.__id__) == ("a", "/a", "a")
    assert (second.__parent__, second.__path__, second.__id__) == (
        "b", "/b", None)
    first.title = "Title"
    assert vars(item) == {"found": (), "title": "Title"}


def test_requirements_and_priority(trail):
    trail.register(Root, "/x")(factory("default"))
    trail.register(Root, "/x", requirements={"kind": Is("a")})(factory("a"))
    trail.register(
        Root, "/x", requirements={"kind": Is("b")}, priority=1)(factory("b"))
    for extra, expected in (
            (None, "default"), ({"kind": "a"}, "a"), ({"kind": "b"}, "b"),
            ({"kind": "c"}, "default")):
        assert trail.resolve(Root(), "/x", extra=extra)[0].found == (expected,)


def test_extra_is_read_at_each_step(trail):
    """A factory can add what the next one requires."""
    extra = {}

    @trail.register(Root, "/kinds/{kind}")
    def get_kind(source, root, *, kind) -> Item:
        source["kind"] = kind
        return Item(kind)

    trail.register(Item, "/x", requirements={"kind": Is("a")})(factory("a"))
    assert trail.resolve(Root(), "/kinds/a/x", extra, extra)[1] == ""
    with pytest.raises(NotFound):
        trail.resolve(Root(), "/kinds/b/x", extra, extra)


def test_find_step_does_not_call_the_factory(trail):
    get_item, variables, stub, rest = trail.find_step(Root(), "/items/none/x")
    assert (variables, stub, rest) == ({"uid": "none"}, "/items/none", "/x")
    assert get_item(None, None, **variables) is None
    assert trail.find_step(Item(), "/items/1") is None
