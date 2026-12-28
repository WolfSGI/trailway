from typing import Any
from wrapt import ObjectProxy


class Located(ObjectProxy):
    """An object, and where it was found.

    The object itself is left untouched: it may be shared, or persistent.
    """

    # wrapt only keeps on the proxy the attributes that its class has.
    # Without a value here, they would be set on the wrapped object.
    __parent__: Any = None
    __path__: str = ""
    __id__: str | None = None

    def __init__(self, wrapped, *,
                 parent: Any, path: str, id: str | None = None):
        super().__init__(wrapped)
        self.__parent__ = parent
        self.__id__ = id
        if type(parent) is Located:
            self.__path__ = parent.__path__ + path
        else:
            self.__path__ = path
