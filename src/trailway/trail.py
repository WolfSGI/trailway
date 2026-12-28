from collections import deque
from collections.abc import Callable, Iterable, Iterator, Mapping
from inspect import Signature, isclass, signature
from types import UnionType
from typing import Any, Union, get_args, get_origin
from autorouting import Router
from autorouting.url import RouteURL
from signature_registries import TypedValue
from .located import Located


# autorouting sorts the routes of a path by namespace: a trail only has one.
FACTORIES = "factories"


class NotFound(LookupError):
    """There is no object for this path.

    Another `LookupError` is a mistake in a factory.
    """


def paths(path: str) -> Iterator[tuple[str, str]]:
    """The path, then its parents, each one with what remains after it."""
    names = [name for name in path.split("/") if name and name != "."]
    path = stub = "/" + "/".join(names)
    while stub:
        yield stub, path[len(stub):]
        stub = stub.rpartition("/")[0]


def announced_classes(annotation: Any) -> list[type]:
    """What a factory says that it returns: several classes in a union."""
    if get_origin(annotation) in (Union, UnionType):
        return [cls for cls in get_args(annotation) if isclass(cls)]
    return [annotation] if isclass(annotation) else []


class Trail(TypedValue[Any, Router]):
    """The factories of the objects, by the class they start from.

    They are also the steps of a graph, from a class to those that a factory
    announces. `reverse` finds the paths in it.

    Several factories can share a path, if their requirements or their
    priorities differ. Otherwise, only the first one would ever be used: the
    second one raises a `ValueError`, when it is added or merged.
    """

    router_class: type[Router] = Router

    def __init__(self):
        super().__init__()
        # For each class, the path and the announced class of its factories.
        self._steps: TypedValue[Any, list[tuple[str, type]]] = TypedValue()
        # What `get_route` found, by start and target.
        self._routes: dict[tuple[type, type], RouteURL] = {}

    def __missing__(self, start: type) -> Router:
        router = self[start] = self.router_class()
        return router

    def _add_steps(self, start: type, steps: Iterable[tuple[str, type]]):
        self._steps.setdefault(start, []).extend(steps)
        # A new dict, after the steps: a thread that is still searching in the
        # former ones writes its result in the former dict.
        self._routes = {}

    def _check_free(
            self,
            start: type,
            path: str,
            factory: Callable,
            requirements: Mapping[str, Any],
            priority: int,
    ):
        router = self.get(start, {})
        group = router[path] if path in router else {}
        for route in group.get(FACTORIES, ()):
            if (route.priority == priority
                    and route.requirements == requirements):
                raise ValueError(
                    f"{path!r} already has {route.component!r} for {start!r}: "
                    f"{factory!r} needs other requirements or another "
                    "priority.")

    def add(
            self,
            start: type,
            path: str,
            factory: Callable,
            requirements: Mapping[str, Any] | None = None,
            priority: int = 0,
    ):
        # The annotations may be written as text, or made so by
        # `from __future__ import annotations`.
        returned = signature(factory, eval_str=True).return_annotation
        if returned is Signature.empty:
            raise TypeError("Factories need to specify a return type.")
        self._check_free(start, path, factory, requirements or {}, priority)
        self[start].add(
            path, FACTORIES, factory,
            requirements=requirements, priority=priority)
        self._add_steps(
            start, [(path, cls) for cls in announced_classes(returned)])

    def register(self, start: type, path: str, **options):
        """The same as `add`, as a decorator."""
        def registration(factory):
            self.add(start, path, factory, **options)
            return factory
        return registration

    def find_step(
            self, start: Any, path: str, extra: Mapping | None = None
    ) -> tuple[Callable, dict[str, Any], str, str] | None:
        """The factory for the longest beginning of a path, not called yet.

        With it, its variables, the part of the path that it accepts, and what
        remains.
        """
        routers = tuple(self.lookup(start.__class__))
        if not routers:
            # Often the last object.
            return None
        for stub, rest in paths(path):
            for router in routers:
                found = router.get(stub, FACTORIES, extra)
                if found:
                    return found.component, found.params, stub, rest
        return None

    def resolve(
            self,
            start: Any,
            path: str,
            source: Any = None,
            extra: Mapping | None = None,
            partial: bool = False,
    ) -> tuple[Any, str]:
        """The object at the end of a path, and what remains of the path.

        Something can only remain if `partial` is true. The source is given to
        the factories, and `extra` to their requirements.
        """
        while step := self.find_step(start, path, extra):
            factory, variables, stub, path = step
            found = factory(source, start, **variables)
            if found is None:
                raise NotFound(stub)
            start = Located(found, parent=start, path=stub)
            if not path:
                return start, ""
        if partial:
            return start, path
        raise NotFound(path)

    def reverse(self, target: type, start: type) -> str:
        """The path from a class to another one, through the factories.

        As in `resolve`, a class has the factories of its parents. The path
        with the fewest steps is used, then the one of the closest parent,
        then the first registered.

        A factory that announces a parent of the target can lead to it, if
        none announces the target itself.
        """
        found = {}
        to_visit = deque([(start, "")])
        while to_visit:
            current, path = to_visit.popleft()
            for steps in self._steps.lookup(current):
                for step, cls in steps:
                    if cls not in found:
                        found[cls] = path + step
                        to_visit.append((cls, found[cls]))

        for cls in target.__mro__:
            if cls in found:
                return found[cls]
        raise LookupError(f"No path found from {start!r} to {target!r}.")

    def get_route(self, target: type, start: type) -> RouteURL:
        """What makes the paths from a class to another one, found once."""
        routes = self._routes
        route = routes.get((start, target))
        if route is None:
            route = RouteURL.from_path(self.reverse(target, start))
            routes[start, target] = route
        return route

    def __ior__(self, other: "Trail"):
        for start, router in other.items():
            for path, group in router.items():
                for route in group[FACTORIES]:
                    self._check_free(start, path, *route)
        # New ones, all made before the first is used: a refused merge changes
        # nothing, and `other` keeps its own.
        self.update({
            start: self.get(start, self.router_class()) | router
            for start, router in other.items()})
        for start, steps in other._steps.items():
            self._add_steps(start, steps)
        return self

    def __or__(self, other: "Trail"):
        new = self.__class__()
        new |= self
        new |= other
        return new
