# trailway

Objects from paths, and paths from objects.

A factory finds an object from its parent and from a piece of path. A trail puts
the factories together, by class: it follows them to find the object of a path,
and it searches in them to write the path of an object.

```python
from trailway import NotFound, Trail


class Library:
    def __init__(self, shelves):
        self.shelves = shelves


class Shelf(dict):
    """The books, by number."""


class Book:
    def __init__(self, title):
        self.title = title


trail = Trail()


@trail.register(Library, "/shelves/{name}")
def get_shelf(source, library, *, name) -> Shelf:
    return library.shelves.get(name)


@trail.register(Shelf, "/books/{number:digit}")
def get_book(source, shelf, *, number) -> Book:
    return shelf.get(int(number))


library = Library({"novels": Shelf({12: Book("Nadja")})})

book, rest = trail.resolve(library, "/shelves/novels/books/12")
assert book.title == "Nadja"
assert rest == ""
```

`get_book` knows nothing about the library. Registered for `Shelf`, it is used
wherever a shelf is found.

## Installation

```
pip install "trailway >= 0.1a1"
```

Python 3.13 or later is needed.

## Finding an object

The longest beginning of the path that a factory accepts is used, then the search
starts again from the object it returned. The paths are those of
[autorouting](https://github.com/HorsemanWSGI/autorouting).

An object has the factories of its class, then those of the parents of its class.
A factory registered for `object` can start from anything.

A factory returns `None` when there is no such object. `NotFound`, a
`LookupError`, is then raised, as when no factory accepts the path:

```python
for path in ("/shelves/novels/books/13", "/shelves/novels/author"):
    try:
        trail.resolve(library, path)
    except NotFound:
        pass
    else:
        raise AssertionError(path)
```

With `partial=True`, what no factory accepts is returned, for something else to
use it, such as the name of a view:

```python
shelf, rest = trail.resolve(library, "/shelves/novels/edit", partial=True)
assert 12 in shelf
assert rest == "/edit"
```

### The source

The first argument of the factories is anything that they need to find the
objects: a request, a connection to a database... The trail gives it to them
without looking at it.

```python
class Author:
    def __init__(self, name):
        self.name = name


@trail.register(Book, "/author")
def get_author(source, book) -> Author:
    return Author(source[book.title])


authors = {"Nadja": "André Breton"}
author, _ = trail.resolve(library, "/shelves/novels/books/12/author", authors)
assert author.name == "André Breton"
```

### Requirements

Several factories can share a path, if their requirements differ. A requirement
is any object with a method `matches`, such as the matchers of PyHamcrest. It
receives the value that `extra` has for its name.

```python
class Is:
    def __init__(self, expected):
        self.expected = expected

    def matches(self, value):
        return value == self.expected


class Draft(Book):
    pass


@trail.register(
    Shelf, "/books/{number:digit}", requirements={"role": Is("editor")})
def get_draft(source, shelf, *, number) -> Draft:
    return Draft("Nadja, corrected")


path = "/shelves/novels/books/12"
found, _ = trail.resolve(library, path, extra={"role": "editor"})
assert found.title == "Nadja, corrected"
found, _ = trail.resolve(library, path, extra={"role": "reader"})
assert found.title == "Nadja"
```

The factory with the most requirements is tried first.

### Replacing a factory

Two factories for the same class and the same path, with the same requirements,
are a mistake: only one of them would ever be used. The second one is refused with
a `ValueError`, even if it comes from another trail that is merged.

```python
class SignedBook(Book):
    pass


def get_signed_book(source, shelf, *, number) -> SignedBook:
    return SignedBook("Nadja, signed")


try:
    trail.register(Shelf, "/books/{number:digit}")(get_signed_book)
except ValueError:
    pass
else:
    raise AssertionError("There are two factories for the same path.")
```

To replace one on purpose, give a `priority` to the new one. The highest is tried
first, whatever the order in which the trails are merged. It is 0 by default.

```python
signed = Trail()
signed.register(Shelf, "/books/{number:digit}", priority=1)(get_signed_book)

for merged in (trail | signed, signed | trail):
    found, _ = merged.resolve(library, "/shelves/novels/books/12")
    assert found.title == "Nadja, signed"
```

A child of the class can also have its own factory for the path: it is used before
the one of its parent.

## Where an object was found

What `resolve` returns is a `Located`: a transparent proxy, that also has the
path of the object and its parent. The object itself is not changed.

```python
assert isinstance(book, Book)
assert book.__path__ == "/shelves/novels/books/12"
assert book.__parent__.__path__ == "/shelves/novels"
assert book.__parent__.__parent__ is library
assert not hasattr(library.shelves["novels"][12], "__path__")
```

## Writing a path

The annotations of the factories tell which class leads to which one: this is why
they are required. A factory can announce several classes, with a union.

```python
assert trail.reverse(Book, Library) == "/shelves/{name}/books/{number:digit}"

route = trail.get_route(Book, Library)
assert route.resolve({"name": "novels", "number": 12}) == (
    "/shelves/novels/books/12", {})
```

The path with the fewest steps is used. `get_route` only searches it once.

## Merging

```python
class Cover:
    pass


covers = Trail()


@covers.register(Book, "/cover")
def get_cover(source, book) -> Cover:
    return Cover()


merged = trail | covers
assert merged.reverse(Cover, Shelf) == "/books/{number:digit}/cover"
```

`|` makes a new trail, `|=` adds to the first one. The other is left as it is.

## With async factories

`find_step` finds the next factory without calling it: the loop can be written
again, with an `await`.

```python
import asyncio
from trailway import Located


async def resolve(trail, start, path, source=None):
    while step := trail.find_step(start, path):
        factory, variables, stub, path = step
        found = await factory(source, start, **variables)
        if found is None:
            raise NotFound(stub)
        start = Located(found, parent=start, path=stub)
        if not path:
            return start
    raise NotFound(path)


async_trail = Trail()


@async_trail.register(Library, "/shelves/{name}")
async def get_shelf_later(source, library, *, name) -> Shelf:
    await asyncio.sleep(0)
    return library.shelves.get(name)


shelf = asyncio.run(resolve(async_trail, library, "/shelves/novels"))
assert shelf.__path__ == "/shelves/novels"
```

## Where it comes from

trailway is the successor of
[buckaroo](https://github.com/HorsemanWSGI/buckaroo), written in 2022, and grew in
the traject resolver of [wolfsgi](https://github.com/WolfSGI/wolfsgi). In 2009,
[traject](https://pypi.org/project/traject/), by Martijn Faassen, already combined
routing and traversal in a similar way.
