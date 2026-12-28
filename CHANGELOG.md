# Changelog

## 0.1a1 (2026-12-28)

The first version. It comes from the traject resolver of
[wolfsgi](https://github.com/WolfSGI/wolfsgi), and replaces
[buckaroo](https://github.com/HorsemanWSGI/buckaroo).

For an application that used buckaroo:

- `buckaroo.Registry` is `trailway.Trail`.
- A factory receives `(source, parent, **variables)`, instead of
  `(path, parent, context, **variables)`. The path is the `__path__` of what is
  found.
- `resolve(start, path, source)` always returns the object and what remains of
  the path. The object is a `Located`, a proxy that knows its path and its
  parent. `NotFound` is raised if a factory returns `None`, and, without
  `partial=True`, if something remains.
- An object has the factories of all the parents of its class. Before, those of
  the first parent that had some hid the others.
- `reverse` follows the parents of the classes too, and raises a `LookupError` if
  there is no path, instead of returning a list. `get_route` makes complete
  paths, with their variables.
- Two factories for the same class and path are refused, unless their
  `requirements` or their `priority` differ.
- The trails can be merged, with `|` and `|=`.
- The paths are those of `autorouting`, instead of `autoroutes`.
