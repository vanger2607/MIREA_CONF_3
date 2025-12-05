from typing import List, Dict, Any
import argparse
import sys
import re

from strictyaml import load as sy_load, Map, Seq, Str, Optional, Any as SYAny


OPCODE_MAP = {
    "LOAD_CONST": 169,
    "READ_MEM": 110,
    "WRITE_MEM": 205,
    "ADD": 204,
}

INSTR_FORMAT = {
    "LOAD_CONST": "load_const",  # B:13, C:5
    "READ_MEM": "standard",  # B:5, C:5
    "WRITE_MEM": "standard",
    "ADD": "standard",
}


NUM_STR_RE = re.compile(r"^\s*(?:0x[0-9A-Fa-f]+|\d+)\s*$")


def parse_number(x) -> int:
    """Parse integer literal: decimal or 0xHEX."""
    if x is None:
        return 0
    if isinstance(x, int):
        return x
    s = str(x).strip()
    if not NUM_STR_RE.match(s):
        raise ValueError(
            f"Bad numeric literal: {s!r} (expected decimal or 0xHEX)")
    return int(s, 16) if s.lower().startswith("0x") else int(s, 10)


# Схема для strictyaml
INSTR_SCHEMA = Map(
    {
        "instr": Str(),
        Optional("A"): SYAny(),
        Optional("B"): SYAny(),
        Optional("C"): SYAny(),
    }
)

PROGRAM_SCHEMA = Map({"program": Seq(INSTR_SCHEMA)})


def pack_instruction(mnemonic: str, A: int, B: int, C: int) -> int:
    """Pack A,B,C into 32-bit word according to instruction format."""
    fmt = INSTR_FORMAT.get(mnemonic.upper())
    if fmt is None:
        raise ValueError(f"Unknown instruction: {mnemonic}")
    if not (0 <= A <= 0xFF):
        raise ValueError(f"A ({A}) must be 0..255 (8 bits)")
    if fmt == "load_const":
        if not (0 <= B <= 0x1FFF):
            raise ValueError(f"B ({B}) out of range for LOAD_CONST (0..8191)")
        if not (0 <= C <= 0x1F):
            raise ValueError(f"C ({C}) out of range for LOAD_CONST (0..31)")
        word = (A & 0xFF) | ((B & 0x1FFF) << 8) | ((C & 0x1F) << 21)
    else:  # standard
        if not (0 <= B <= 0x1F):
            raise ValueError(f"B ({B}) out of range for standard (0..31)")
        if not (0 <= C <= 0x1F):
            raise ValueError(f"C ({C}) out of range for standard (0..31)")
        word = (A & 0xFF) | (B << 8) | (C << 13)
    return word


def load_and_validate_yaml(path: str) -> Dict[str, Any]:
    """Load YAML program and validate using strictyaml schema."""
    with open(path, "r", encoding="utf-8") as f:
        content = f.read()
    parsed = sy_load(content, PROGRAM_SCHEMA)
    return parsed.data


def assemble_from_yaml(path: str) -> List[Dict[str, Any]]:
    """Translate YAML program into IR with machine words."""
    data = load_and_validate_yaml(path)
    prog = data.get("program", [])
    if not isinstance(prog, list):
        raise ValueError("'program' must be a list")
    ir: List[Dict[str, Any]] = []
    for item in prog:
        mnemonic = str(item.get("instr")).upper()
        if not mnemonic:
            raise ValueError("Instruction missing 'instr' field")

        A_field = item.get("A", None)
        if A_field is None:
            if mnemonic in OPCODE_MAP:
                A = OPCODE_MAP[mnemonic]
            else:
                raise ValueError(
                    f"A not provided and unknown opcode for {mnemonic}")
        else:
            A = parse_number(A_field)
            if mnemonic in OPCODE_MAP and A != OPCODE_MAP[mnemonic]:
                raise ValueError(
                    f"A ({A}) does not match known opcode "
                    f"{OPCODE_MAP[mnemonic]} for {mnemonic}"
                )
        B = parse_number(item.get("B", 0))
        C = parse_number(item.get("C", 0))

        word = pack_instruction(mnemonic, A, B, C)
        ir.append({"mnemonic": mnemonic, "A": A, "B": B, "C": C, "word": word})
    return ir


def word_to_bytes_le(word: int) -> bytes:
    """Return 4 bytes little-endian for 32-bit word."""
    return bytes([(word >> (8 * i)) & 0xFF for i in range(4)])


def print_ir(ir: List[Dict[str, Any]], spec_style: bool = False) -> None:
    """
    Print IR.

    If spec_style is True, print only lines with bytes in spec format:
      0xA9, 0x7D, 0x42, 0x00
    Otherwise print verbose per-instruction info.
    """
    for i, e in enumerate(ir, start=1):
        bs = word_to_bytes_le(e["word"])
        if spec_style:
            print(", ".join(f"0x{b:02X}" for b in bs))
        else:
            print(f"CMD {i}: {e['mnemonic']}")
            print(f" A = {e['A']}")
            print(f" B = {e['B']}")
            print(f" C = {e['C']}")
            print(" bytes: " + " ".join(f"{b:02X}" for b in bs))
            print()


def write_binary(ir: List[Dict[str, Any]], out_path: str) -> int:
    """Write assembled words to binary (little-endian).
    Return bytes written."""
    total = 0
    with open(out_path, "wb") as f:
        for e in ir:
            bs = word_to_bytes_le(e["word"])
            f.write(bs)
            total += len(bs)
    return total


def build_argparser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Assembler using strictyaml" " (YAML -> IR/binary)"
    )
    p.add_argument("src", help="Source YAML file (program)")
    p.add_argument("--out", "-o", help="Output binary file")
    p.add_argument(
        "--test",
        "-t",
        action="store_true",
        help="Test mode: print IR to stdout",
    )
    return p


def main(argv: List[str]) -> int:
    ap = build_argparser()
    args = ap.parse_args(argv)
    try:
        ir = assemble_from_yaml(args.src)
    except Exception as ex:
        print(f"Error assembling {args.src}: {ex}", file=sys.stderr)
        return 2

    # Requirement: print number of assembled commands
    print(f"Assembled {len(ir)} commands.")

    # Requirement: in test mode print bytes in spec format
    if args.test:
        print_ir(ir, spec_style=True)
    else:
        print_ir(ir, spec_style=False)

    if args.out:
        try:
            nbytes = write_binary(ir, args.out)
            print(f"Wrote {nbytes} bytes to {args.out}")
        except Exception as ex:
            print(
                f"Error writing output file {args.out}: {ex}", file=sys.stderr)
            return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
