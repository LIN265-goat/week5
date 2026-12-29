"""Minimal ROS1 bag (V2.0) reader for the Week5 input bag.

The course environment does not contain ROS, so this module implements only
what the assignment needs: record framing, ROS1 message serialization for
LaserScan / TFMessage / Odometry, and the LZ4 frame decompressor used by the
bag chunks.  It is intentionally dependency-free (standard library only).
"""

from __future__ import annotations

import bz2
import math
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

BAG_MAGIC = b"#ROSBAG V2.0\n"


# ---------------------------------------------------------------------------
# LZ4 frame decoder (pure Python)
# ---------------------------------------------------------------------------
def _lz4_block_decompress(src: bytes) -> bytes:
    """Decode one raw LZ4 block (without frame header)."""
    dst = bytearray()
    i = 0
    n = len(src)
    while i < n:
        token = src[i]
        i += 1
        literal_len = token >> 4
        if literal_len == 15:
            while True:
                b = src[i]
                i += 1
                literal_len += b
                if b != 255:
                    break
        if literal_len:
            dst += src[i : i + literal_len]
            i += literal_len
        if i >= n:
            break

        offset = src[i] | (src[i + 1] << 8)
        i += 2
        match_len = token & 0x0F
        if match_len == 15:
            while True:
                b = src[i]
                i += 1
                match_len += b
                if b != 255:
                    break
        match_len += 4
        start = len(dst) - offset
        if start < 0:
            raise ValueError("invalid LZ4 match offset")
        if offset >= match_len:
            dst += dst[start : start + match_len]
        else:
            # Overlapping copy: repeat the last `offset` bytes.
            pattern = bytes(dst[start:])
            repeats, remainder = divmod(match_len, offset)
            dst += pattern * repeats + pattern[:remainder]
    return bytes(dst)


def _lz4_frame_decompress(data: bytes) -> bytes:
    """Decode a complete LZ4 frame (magic, header, blocks, end mark)."""
    if data[:4] != b"\x04\x22\x4d\x18":
        raise ValueError("not an LZ4 frame")
    flg = data[4]
    i = 6  # magic(4) + FLG + BD
    if flg & 0x08:  # content size
        i += 8
    if flg & 0x01:  # dictionary id
        i += 4
    i += 1  # header checksum

    out = bytearray()
    while True:
        block_size = struct.unpack_from("<I", data, i)[0]
        i += 4
        if block_size == 0:
            break
        raw_block = bool(block_size & 0x80000000)
        block_size &= 0x7FFFFFFF
        block = data[i : i + block_size]
        i += block_size
        out += block if raw_block else _lz4_block_decompress(block)
        if flg & 0x10:  # per-block checksum
            i += 4
    if flg & 0x04:  # content checksum
        i += 4
    return bytes(out)


def decompress_chunk(data: bytes, compression: bytes) -> bytes:
    if compression in (b"", b"none", b"None"):
        return data
    if compression == b"lz4":
        return _lz4_frame_decompress(data)
    if compression == b"bz2":
        return bz2.decompress(data)
    raise ValueError(f"unsupported bag chunk compression: {compression!r}")


# ---------------------------------------------------------------------------
# Bag record helpers
# ---------------------------------------------------------------------------
def _parse_header_fields(buf: bytes) -> dict[str, bytes]:
    fields: dict[str, bytes] = {}
    i = 0
    while i < len(buf):
        if i + 4 > len(buf):
            raise ValueError("truncated header field length")
        field_len = struct.unpack_from("<I", buf, i)[0]
        i += 4
        if i + field_len > len(buf):
            raise ValueError("truncated header field")
        key, value = buf[i : i + field_len].split(b"=", 1)
        fields[key.decode("utf-8", "replace")] = value
        i += field_len
    return fields


@dataclass
class _Connection:
    topic: str
    msg_type: str
    header: dict[str, bytes]


@dataclass
class RosMessage:
    topic: str
    msg_type: str
    bag_time_sec: int
    bag_time_nsec: int
    data: bytes

    @property
    def bag_time_ns(self) -> int:
        return self.bag_time_sec * 1_000_000_000 + self.bag_time_nsec


def _iter_records(buf: bytes) -> Iterator[tuple[dict[str, bytes], bytes]]:
    i = 0
    n = len(buf)
    while i < n:
        if i + 4 > n:
            raise ValueError("truncated record header length")
        header_len = struct.unpack_from("<I", buf, i)[0]
        i += 4
        header = buf[i : i + header_len]
        i += header_len
        if i + 4 > n:
            raise ValueError("truncated record data length")
        data_len = struct.unpack_from("<I", buf, i)[0]
        i += 4
        data = buf[i : i + data_len]
        i += data_len
        yield _parse_header_fields(header), data


def _register_connection(
    connections: dict[int, _Connection], fields: dict[str, bytes], data: bytes
) -> None:
    conn_id = struct.unpack("<I", fields["conn"])[0]
    header = _parse_header_fields(data)
    connections[conn_id] = _Connection(
        topic=fields["topic"].decode("utf-8", "replace"),
        msg_type=header.get("type", b"").decode("utf-8", "replace"),
        header=header,
    )


def iter_bag_messages(path: str | Path) -> Iterator[RosMessage]:
    """Yield every message in a ROS1 V2.0 bag, decompressing chunks."""
    path = Path(path)
    connections: dict[int, _Connection] = {}
    with path.open("rb") as f:
        magic = f.readline()
        if magic != BAG_MAGIC:
            raise ValueError(f"not a ROS bag V2.0 file: {magic!r}")

        while True:
            first = f.read(4)
            if not first:
                break
            header_len = struct.unpack("<I", first)[0]
            header = f.read(header_len)
            data_len = struct.unpack("<I", f.read(4))[0]
            data = f.read(data_len)
            fields = _parse_header_fields(header)
            op = fields["op"][0]

            if op == 0x07:  # connection
                _register_connection(connections, fields, data)
            elif op == 0x05:  # chunk
                raw = decompress_chunk(data, fields.get("compression", b"none"))
                for inner_fields, inner_data in _iter_records(raw):
                    inner_op = inner_fields["op"][0]
                    if inner_op == 0x07:
                        _register_connection(connections, inner_fields, inner_data)
                    elif inner_op == 0x02:
                        conn_id = struct.unpack("<I", inner_fields["conn"])[0]
                        sec, nsec = struct.unpack("<II", inner_fields["time"])
                        conn = connections[conn_id]
                        yield RosMessage(
                            conn.topic, conn.msg_type, sec, nsec, inner_data
                        )
            elif op == 0x02:  # message outside a chunk (rare, but legal)
                conn_id = struct.unpack("<I", fields["conn"])[0]
                sec, nsec = struct.unpack("<II", fields["time"])
                conn = connections[conn_id]
                yield RosMessage(conn.topic, conn.msg_type, sec, nsec, data)
            # op 0x03 (bag header), 0x04 (index data), 0x06 (chunk info) ignored


# ---------------------------------------------------------------------------
# ROS1 message deserialization
# ---------------------------------------------------------------------------
class _Reader:
    __slots__ = ("buf", "i")

    def __init__(self, buf: bytes):
        self.buf = buf
        self.i = 0

    def u32(self) -> int:
        value = struct.unpack_from("<I", self.buf, self.i)[0]
        self.i += 4
        return value

    def f32(self) -> float:
        value = struct.unpack_from("<f", self.buf, self.i)[0]
        self.i += 4
        return value

    def f64(self) -> float:
        value = struct.unpack_from("<d", self.buf, self.i)[0]
        self.i += 8
        return value

    def string(self) -> str:
        length = self.u32()
        value = self.buf[self.i : self.i + length].decode("utf-8", "replace")
        self.i += length
        return value

    def header(self) -> dict:
        return {
            "seq": self.u32(),
            "sec": self.u32(),
            "nsec": self.u32(),
            "frame_id": self.string(),
        }


@dataclass
class LaserScan:
    seq: int
    stamp_sec: int
    stamp_nsec: int
    frame_id: str
    angle_min: float
    angle_max: float
    angle_increment: float
    time_increment: float
    scan_time: float
    range_min: float
    range_max: float
    ranges: list[float]
    intensities: list[float]

    @property
    def stamp_ns(self) -> int:
        return self.stamp_sec * 1_000_000_000 + self.stamp_nsec


def parse_laserscan(data: bytes) -> LaserScan:
    r = _Reader(data)
    header = r.header()
    values = [r.f32() for _ in range(7)]
    n_ranges = r.u32()
    ranges = [r.f32() for _ in range(n_ranges)]
    n_intensities = r.u32()
    intensities = [r.f32() for _ in range(n_intensities)]
    if r.i != len(data):
        raise ValueError(f"LaserScan parser left {len(data) - r.i} bytes")
    return LaserScan(
        seq=header["seq"],
        stamp_sec=header["sec"],
        stamp_nsec=header["nsec"],
        frame_id=header["frame_id"],
        angle_min=values[0],
        angle_max=values[1],
        angle_increment=values[2],
        time_increment=values[3],
        scan_time=values[4],
        range_min=values[5],
        range_max=values[6],
        ranges=ranges,
        intensities=intensities,
    )


@dataclass
class TransformStamped:
    parent: str
    child: str
    stamp_sec: int
    stamp_nsec: int
    tx: float
    ty: float
    tz: float
    qx: float
    qy: float
    qz: float
    qw: float

    @property
    def stamp_ns(self) -> int:
        return self.stamp_sec * 1_000_000_000 + self.stamp_nsec


def parse_tfmessage(data: bytes) -> list[TransformStamped]:
    r = _Reader(data)
    n = r.u32()
    out: list[TransformStamped] = []
    for _ in range(n):
        header = r.header()
        child = r.string()
        tx, ty, tz = (r.f64(), r.f64(), r.f64())
        qx, qy, qz, qw = (r.f64(), r.f64(), r.f64(), r.f64())
        out.append(
            TransformStamped(
                parent=header["frame_id"],
                child=child,
                stamp_sec=header["sec"],
                stamp_nsec=header["nsec"],
                tx=tx,
                ty=ty,
                tz=tz,
                qx=qx,
                qy=qy,
                qz=qz,
                qw=qw,
            )
        )
    if r.i != len(data):
        raise ValueError(f"TFMessage parser left {len(data) - r.i} bytes")
    return out


@dataclass
class Odometry:
    frame_id: str
    child_frame_id: str
    stamp_sec: int
    stamp_nsec: int
    x: float
    y: float
    z: float
    qx: float
    qy: float
    qz: float
    qw: float

    @property
    def stamp_ns(self) -> int:
        return self.stamp_sec * 1_000_000_000 + self.stamp_nsec


def parse_odometry(data: bytes) -> Odometry:
    r = _Reader(data)
    header = r.header()
    child = r.string()
    x, y, z = (r.f64(), r.f64(), r.f64())
    qx, qy, qz, qw = (r.f64(), r.f64(), r.f64(), r.f64())
    # 36 pose covariance doubles
    for _ in range(36):
        r.f64()
    # twist: 6 doubles + 36 covariance doubles
    for _ in range(6 + 36):
        r.f64()
    if r.i != len(data):
        raise ValueError(f"Odometry parser left {len(data) - r.i} bytes")
    return Odometry(
        frame_id=header["frame_id"],
        child_frame_id=child,
        stamp_sec=header["sec"],
        stamp_nsec=header["nsec"],
        x=x,
        y=y,
        z=z,
        qx=qx,
        qy=qy,
        qz=qz,
        qw=qw,
    )


def quaternion_yaw(qx: float, qy: float, qz: float, qw: float) -> float:
    return math.atan2(2.0 * (qw * qz + qx * qy), 1.0 - 2.0 * (qy * qy + qz * qz))


def transform_point_2d(
    point_x: float,
    point_y: float,
    tx: float,
    ty: float,
    qx: float,
    qy: float,
    qz: float,
    qw: float,
) -> tuple[float, float]:
    """Rotate an XY point by the yaw of a quaternion, then translate it."""
    yaw = quaternion_yaw(qx, qy, qz, qw)
    cos_yaw = math.cos(yaw)
    sin_yaw = math.sin(yaw)
    return (
        tx + cos_yaw * point_x - sin_yaw * point_y,
        ty + sin_yaw * point_x + cos_yaw * point_y,
    )
