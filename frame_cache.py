"""Decode animation frames on first use and retain them for later playback."""

from __future__ import annotations

from collections.abc import Callable, Iterator, Sequence
import operator
from typing import Generic, TypeVar, overload


Frame = TypeVar("Frame")


class LazyFrames(Sequence[Frame], Generic[Frame]):
    """A read-only frame sequence whose loader receives a zero-based index.

    Successful results, including ``None`` for an empty frame, are cached.
    Loader exceptions propagate and leave that frame available for a retry.
    """

    def __init__(self, count: int, loader: Callable[[int], Frame]) -> None:
        self._count = operator.index(count)
        if self._count < 0:
            raise ValueError("Frame count cannot be negative")
        self._loader = loader
        self._frames: dict[int, Frame] = {}

    def __len__(self) -> int:
        return self._count

    @property
    def loaded_count(self) -> int:
        """Number of frames successfully decoded and retained."""
        return len(self._frames)

    @overload
    def __getitem__(self, index: int) -> Frame: ...

    @overload
    def __getitem__(self, index: slice) -> list[Frame]: ...

    def __getitem__(self, index: int | slice) -> Frame | list[Frame]:
        if isinstance(index, slice):
            return [self[i] for i in range(*index.indices(self._count))]
        frame_index = operator.index(index)
        if frame_index < 0:
            frame_index += self._count
        if not 0 <= frame_index < self._count:
            raise IndexError("Frame index out of range")
        if frame_index not in self._frames:
            self._frames[frame_index] = self._loader(frame_index)
        return self._frames[frame_index]

    def __iter__(self) -> Iterator[Frame]:
        # Explicit bounds keep an IndexError from the decoder from being
        # mistaken for the end of the sequence by Sequence's default iterator.
        for index in range(self._count):
            yield self[index]
