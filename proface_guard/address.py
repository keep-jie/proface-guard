"""Address semantics. Driver IDs come from the project's device manager, never its title."""
from dataclasses import dataclass, replace
import re


@dataclass(frozen=True)
class Profile:
    code: int
    xy_base: int | None  # None for the six-digit Modbus profile
    digits: dict[str, int]


PROFILES = {
    "MIT_QETH": Profile(131076, 16, dict(X=5, Y=5, M=6, D=7, B=5, W=6, ZR=7, R=5)),
    "MIT_SLMP": Profile(131085, 16, dict(X=7, Y=7, M=8, D=8, B=7, W=7, ZR=8, R=5)),
    "MITFXETH": Profile(131083, 8, dict(X=3, Y=3, M=4, D=4, R=5)),
    "MOD_GRE": Profile(2555905, None, {}),
    "MOD_TCPM": Profile(196609, None, {}),
}
BY_ID = {profile.code: driver for driver, profile in PROFILES.items()}
NODE = re.compile(r"\[([^\[\]\s/\\:]{1,48})\]([A-Za-z0-9.]+)", re.ASCII)
DEVICE = re.compile(r"(ZR|[XYMDBWR])([0-9A-F]+)(?:\.([0-9A-F]))?", re.ASCII)
MODBUS = re.compile(r"([0134])([0-9]{5})", re.ASCII)


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


@dataclass(frozen=True)
class Address:
    driver: str
    node: str
    area: str
    value: int
    radix: int
    width: int
    bit: int | None = None

    @property
    def normalized(self):
        """Match GP-Pro EX address padding without conflating Modbus tables."""
        fmt = {8: "o", 10: "d", 16: "X"}[self.radix]
        digits = PROFILES[self.driver].digits.get(self.area, 5)
        suffix = "" if self.bit is None else f".{self.bit:X}"
        return f"[{self.node}]{self.area}{self.value:0{digits}{fmt}}{suffix}"

    def on_node(self, name):
        """Match device identities without guessing a spelling for the native parser."""
        require(self.node.casefold() == name.casefold(), "禁止跨 PLC 转移 / node change")
        return self if name == self.node else replace(self, node=name)

    def cells(self):
        # Bit masks allow D20.1, D20.2 to coexist, but a word at D20 overlaps both.
        mask = (1 << self.bit) if self.bit is not None else 0xFFFF
        for offset in range(2 if self.width == 32 else 1):
            yield (self.node.casefold(), self.area, self.value + offset), mask

    @property
    def writable(self):
        if self.driver in ("MOD_GRE", "MOD_TCPM"):
            return self.area in ("0", "4")
        return self.area != "X"


def parse(driver: str, raw: str, width: int) -> Address:
    require(driver in PROFILES, f"未知驱动 / unsupported driver {driver}")
    require(type(width) is int and width in (1, 16, 32), "Width must be 1, 16 or 32")
    match = NODE.fullmatch(raw)
    require(match, f"地址必须包含设备名 / explicit [PLC] prefix required: {raw}")
    node, body = match.groups()
    body = body.upper()
    profile = PROFILES[driver]
    if profile.xy_base is None:
        match = MODBUS.fullmatch(body)
        require(match, f"Modbus requires six digits, including the table digit: {raw}")
        area, number = match.groups()
        value = int(number)
        require(1 <= value <= 65536 - (width == 32), "Modbus reference out of range")
        require((area in "01") == (width == 1), f"Modbus table and width differ: {raw}")
        return Address(driver, node, area, value, 10, width)
    match = DEVICE.fullmatch(body)
    require(match, f"地址格式不支持 / unsupported device syntax: {raw}")
    area, number, bit = match.groups()
    require(area in profile.digits, f"Unsupported {driver} area: {area}")
    bit_device = area in ("X", "Y", "M", "B")
    require(not (bit_device and bit), f"Unexpected word bit: {raw}")
    require((bit_device or bit is not None) == (width == 1), f"位宽不符 / wrong width: {raw}")
    radix = profile.xy_base if area in ("X", "Y") else 16 if area in ("W", "B") else 10
    require(len(number) <= profile.digits[area], f"Too many digits for {driver}: {raw}")
    try:
        value = int(number, radix)
    except ValueError:
        raise ValueError(f"{driver} {area} 为 {radix} 进制 / invalid base {radix}: {raw}") from None
    require(value + (width == 32) < radix ** profile.digits[area], "Address width overflows area")
    return Address(driver, node, area, value, radix, width,
                   int(bit, 16) if bit is not None else None)


def inspect_address(driver, raw, width, offset=None):
    addr = parse(driver, raw, width)
    details = dict(driver=driver, node=addr.node, area=addr.area, radix=addr.radix,
                   decimal=addr.value, bit=addr.bit, normalized=addr.normalized,
                   width=width, writable_area=addr.writable)
    if offset is not None:
        require(type(offset) is int, "Offset must be an integer")
        require(addr.value + offset >= 0, "Negative target")
        moved = replace(addr, value=addr.value + offset)
        require(parse(driver, moved.normalized, width) == moved, "Offset out of range")
        details.update(offset=offset, shifted=moved.normalized)
    return details
