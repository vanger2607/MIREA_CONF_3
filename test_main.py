import main

SAMPLE_YAML = """program:
  - instr: LOAD_CONST
    B: 637        # константа
    C: 2          # адрес регистра для результата

  - instr: READ_MEM
    B: 6          # адрес регистра назначения
    C: 27         # адрес регистра с адресом исходных данных

  - instr: WRITE_MEM
    B: 25         # адрес регистра назначения в памяти
    C: 27         # адрес регистра с исходным значением

  - instr: ADD
    B: 9          # адрес регистра для первого операнда и результата
    C: 6          # адрес регистра со вторым операндом
"""

EXPECTED_BYTES = [
    bytes([0xA9, 0x7D, 0x42, 0x00]),
    bytes([0x6E, 0x66, 0x03, 0x00]),
    bytes([0xCD, 0x79, 0x03, 0x00]),
    bytes([0xCC, 0xC9, 0x00, 0x00]),
]

# Instruction tuples used for clearer error messages: (mnemonic, A, B, C)
INSTRUCTIONS = [
    ("LOAD_CONST", 169, 637, 2),
    ("READ_MEM", 110, 6, 27),
    ("WRITE_MEM", 205, 25, 27),
    ("ADD", 204, 9, 6),
]


def assert_lines_equal_per_item(expected_lines, actual_lines):
    """Helper: compare lines one-by-one with clear messages."""
    assert len(actual_lines) == len(expected_lines), (
        f"Different number of lines: expected {len(expected_lines)}, "
        f"got {len(actual_lines)}.\n"
        f"Expected:\n{expected_lines}\n\nGot:\n{actual_lines}"
    )
    for idx, (exp, act) in enumerate(zip(expected_lines, actual_lines)):
        if exp != act:
            # Determine if this line relates to a particular instruction
            if idx == 0:
                context = "header (count)"
            else:
                # For verbose mode groups: after header each instruction
                # has 6 lines:
                # CMD, A, B, C, bytes, blank
                group_idx = (idx - 1) // 6  # 0-based instruction index
                if 0 <= group_idx < len(INSTRUCTIONS):
                    instr = INSTRUCTIONS[group_idx]
                    context = f"instruction #{group_idx + 1} {instr}"
                else:
                    # For test mode (spec format) lines after header
                    #  are one-per-instruction
                    spec_idx = idx - 1
                    if 0 <= spec_idx < len(INSTRUCTIONS):
                        instr = INSTRUCTIONS[spec_idx]
                        context = (f"spec-bytes for instruction "
                                   f"#{spec_idx + 1} {instr}")
                    else:
                        context = f"line {idx}"
            raise AssertionError(
                f"Line {idx} mismatch ({context}):\n"
                f"  Expected: '{exp}'\n"
                f"  Actual:   '{act}'"
            )


def test_main_test_mode(tmp_path, capsys):
    """main([... '--test']) prints count and spec-format byte lines exactly."""
    src = tmp_path / "test.yaml"
    src.write_text(SAMPLE_YAML, encoding="utf-8")

    exit_code = main.main([str(src), "--test"])
    assert exit_code == 0

    captured = capsys.readouterr()
    lines = captured.out.splitlines()
    expected_lines = ["Assembled 4 commands."]
    for b in EXPECTED_BYTES:
        expected_lines.append(", ".join(f"0x{byte:02X}" for byte in b))

    assert_lines_equal_per_item(expected_lines, lines)


def test_main_non_test_mode(tmp_path, capsys):
    """main([...]) (without --test) prints verbose output and exact lines."""
    src = tmp_path / "test.yaml"
    src.write_text(SAMPLE_YAML, encoding="utf-8")

    exit_code = main.main([str(src)])
    assert exit_code == 0

    captured = capsys.readouterr()
    lines = captured.out.splitlines()

    expected_lines = ["Assembled 4 commands."]
    for idx, (mn, a, b, c) in enumerate(INSTRUCTIONS, start=1):
        byte_str = " ".join(f"{byte:02X}" for byte in EXPECTED_BYTES[idx - 1])
        expected_lines.append(f"CMD {idx}: {mn}")
        expected_lines.append(f" A = {a}")
        expected_lines.append(f" B = {b}")
        expected_lines.append(f" C = {c}")
        expected_lines.append(f" bytes: {byte_str}")
        expected_lines.append("")
    assert_lines_equal_per_item(expected_lines, lines)


def test_write_binary(tmp_path):
    """main with --out writes binary file with expected 16 bytes."""
    src = tmp_path / "test.yaml"
    out = tmp_path / "out.bin"
    src.write_text(SAMPLE_YAML, encoding="utf-8")

    exit_code = main.main([str(src), "--out", str(out)])
    assert exit_code == 0

    data = out.read_bytes()
    assert len(data) == 16
    for i, expected in enumerate(EXPECTED_BYTES):
        chunk = data[i * 4: (i + 1) * 4]
        assert (
            chunk == expected
        ), f"Binary chunk #{i} mismatch: expected {expected}, got {chunk}"
