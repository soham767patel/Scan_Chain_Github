"""ECE598 two-phase scan chain over FT232H GPIO.

The chip's scan port is a LATCH-BASED, TWO-PHASE NON-OVERLAPPING chain -- not
JTAG, not a single-clock flop chain.  The fabricated netlist is 228 LHQD1
latches with muxes and zero flip-flops, so:

  * There is no minimum shift rate.  USB jitter is harmless; we do not need
    the MPSSE pacing trick (which would clock the chip -- see
    FT232H_MPSSE.paced_gpio_sequence).
  * The chain has no reset.  It works with rst_n held low, which is exactly
    how you configure the clock before first light.

Three operations, and only three (course RTL: share/block_scan.sv):

    SHIFT    phi then phi_bar, never overlapping          one bit along the chain
    UPDATE   pulse scan_load_chip                         chain -> static_* latches
    CAPTURE  scan_load_chain=1, pulse phi then phi_bar    chip state -> chain

CAPTURE needs the phi/phi_bar pulse because load_chain only selects what the
master latches take (scan_next = load_chain ? scan_load : shifted chain).

Bit order: LSB first.  Chip bit 0 (static_wen) is shifted in first and comes
out of scan_data_out first.  A Python list `bits` therefore uses the chip's
own numbering: bits[i] is chip bit i, for writing and for reading.

On top of the chain, ScanBus replays the chip's own testbench tasks
(group3 design, verilog_scan_clk_top/test/test_scan.sv): write_stuff,
read_stuff and write_clk, including the scan_id handshake.

Chip vs. course tutorial: the chip's share/group_mux.v latches the clock
configuration only while scan_id = 1 (sel_clk & static_wen & scan_id), so a
clock-generator write pulses scan_id 0 -> 1 -> 0 exactly like write_clk. The
tutorial copy of group_mux.sv omits that term and also declares Group_ID one
bit wide, which makes the clock target unreachable -- trust the chip file.
"""

from __future__ import annotations

import time

from ece598_board import (PINS, Board, C_DATA_OUT, C_DIR, D_DIR, D_TRIGGER,
                          LOAD_CHAIN_ACTIVE_HIGH, LOAD_CHIP_ACTIVE_HIGH)

# Logical scan chain length per block, from share/block_scan.sv.
# Verify per block with test_05_chain_length.py before trusting a bit map.
DEFAULT_CHAIN_LENGTH = 87

# Result bytes per USB round trip when sampling data_out.  Each sampled bit
# returns one byte and the FT232H RX FIFO is 1 KB, so stay well under 1024.
BITS_PER_CHUNK = 512

# Fast scan mode (measured on the chip with a Saleae, 2026-11-29).  The FT232H
# executes one GPIO write every ~580 ns with the kit's 1 MHz TCK, but every
# ~200 ns with the MPSSE clock at 30 MHz.  Four writes per bit then give
# 0.8 us/bit (1.25 Mbit/s) with >= 160 ns between phi falling and phi_bar
# rising; random, alternating, solid and walking patterns all read back clean,
# and data_out settles within 40 ns of phi_bar rising.  The fast clock is set
# only inside each scan transfer and restored at its end, so clock_cycles()
# on clk_i (= TCK) keeps the frequency Board.open() chose.
FAST_GPIO_CLOCK = b"\x8A\x86\x00\x00"    # 60 MHz base, divisor 0 -> 30 MHz
GPIO_WRITE_US = {True: 0.2, False: 0.6}  # measured time per GPIO write


class ScanError(Exception):
    pass


class Scan:
    """Shift / update / capture on one block's scan chain.

    fast=True (default): 30 MHz engine clock + 4 GPIO writes per bit.
    fast=False: the original 5 writes per bit at the board's TCK (slower,
    larger margins) -- use it if a new board misbehaves.
    """

    def __init__(self, board: Board, length: int = DEFAULT_CHAIN_LENGTH,
                 scan_id: int = 0, verbose: bool = True, fast: bool = True):
        self.board = board
        self.length = length
        self.verbose = verbose
        self.fast = fast
        self._bit_cache: dict = {}          # (c, bit, sample) -> (bytes, c)
        self.scan_id = 1 if scan_id else 0
        self.board.set(scan_id=self.scan_id, phi=0, phi_bar=0, data_in=0)

    def _log(self, msg: str) -> None:
        if self.verbose:
            print(f"  [scan] {msg}")

    # -- command compilation -------------------------------------------------
    # Each _op_* takes the ACBUS byte the pins are at, returns the MPSSE bytes
    # for that step and the ACBUS byte afterwards, so a whole register access
    # can be compiled into ONE USB transfer (see ScanBus).
    @staticmethod
    def _apply(c: int, **signals: int) -> int:
        for name, value in signals.items():
            bank, bit, is_out = PINS[name]
            if bank != "C" or not is_out:
                raise ValueError(f"{name!r} is not an ACBUS output")
            c = (c | (1 << bit)) if value else (c & ~(1 << bit))
        return c & 0xFF

    @staticmethod
    def _cmd(states: list[int]) -> bytes:
        out = bytearray()
        for value in states:
            out += bytes([0x82, value & 0xFF, C_DIR])
        return bytes(out)

    def _shift_states(self, bit: int, c: int | None = None) -> list[int]:
        r"""ACBUS bytes that shift one bit; phases never overlap.

            fast (4 writes)              safe (5 writes)
            din  =<    bit    >==        din  --<      bit      >--
            phi  _/--\_________          phi  ___/---\____________
            phib _______/--\___          phib __________/---\_____

        In fast mode data_in changes in the same write that raises phi.  The
        master latch is transparent while phi = 1 and captures on phi
        falling, one write (~200 ns) later, so the data is stable through
        the capturing edge.
        """
        c = self.board.c_value if c is None else c

        def s(phi: int, phi_bar: int) -> int:
            return self._apply(c, data_in=bit, phi=phi, phi_bar=phi_bar)

        if self.fast:
            return [s(1, 0), s(0, 0), s(0, 1), s(0, 0)]
        return [s(0, 0), s(1, 0), s(0, 0), s(0, 1), s(0, 0)]

    def _op_shift(self, c: int, bits: list[int],
                  sample: bool = False) -> tuple[bytes, int]:
        """Shift `bits` in (bits[0] first); with sample=True, read data_out
        (0x83) before each shift -- the bit presented there is the one you
        want, shifting first would lose it.  Ends with data_in = 0."""
        out = bytearray()
        cache = self._bit_cache
        for bit in bits:
            key = (c, 1 if bit else 0, sample)
            hit = cache.get(key)
            if hit is None:
                states = self._shift_states(key[1], c)
                if not sample:
                    part = self._cmd(states)
                elif self.fast:
                    # data_out last changed at the previous phi_bar rise,
                    # >= one write (~200 ns) ago; measured settling < 40 ns.
                    part = b"\x83" + self._cmd(states)
                else:
                    part = self._cmd(states[:1]) + b"\x83" + self._cmd(states[1:])
                hit = cache[key] = (part, states[-1])
            out += hit[0]
            c = hit[1]
        if bits:
            c = self._apply(c, data_in=0)
            out += self._cmd([c])
        return bytes(out), c

    def _op_update(self, c: int) -> tuple[bytes, int]:
        on, off = (1, 0) if LOAD_CHIP_ACTIVE_HIGH else (0, 1)
        states = [self._apply(c, load_chip=off), self._apply(c, load_chip=on),
                  self._apply(c, load_chip=off)]
        return self._cmd(states), states[-1]

    def _op_capture(self, c: int) -> tuple[bytes, int]:
        on, off = (1, 0) if LOAD_CHAIN_ACTIVE_HIGH else (0, 1)
        a = self._apply
        states = [
            a(c, load_chain=on,  phi=0, phi_bar=0),
            a(c, load_chain=on,  phi=1, phi_bar=0),
            a(c, load_chain=on,  phi=0, phi_bar=0),
            a(c, load_chain=on,  phi=0, phi_bar=1),
            a(c, load_chain=on,  phi=0, phi_bar=0),
            a(c, load_chain=off, phi=0, phi_bar=0),
        ]
        return self._cmd(states), states[-1]

    def _op_scan_id(self, c: int, level: int) -> tuple[bytes, int]:
        c = self._apply(c, scan_id=1 if level else 0)
        return self._cmd([c]), c

    def _op_delay(self, c: int, us: float) -> tuple[bytes, int]:
        """Hold the pins for ~us microseconds inside the transfer."""
        writes = max(1, int(-(-us // GPIO_WRITE_US[self.fast])))
        return self._cmd([c] * writes), c

    def _transfer(self, cmd: bytes, c_final: int, results: int = 0) -> bytes:
        """Send one compiled command stream; return `results` sampled bytes."""
        ft = self.board.ft
        if self.fast:
            cmd = FAST_GPIO_CLOCK + cmd + ft.clock_command()
        if results:
            cmd += b"\x87"                                  # send-immediate
        ft.send(cmd)
        self.board.adopt_c(c_final)
        if not results:
            return b""
        raw = ft.read(results)
        if len(raw) != results:
            raise ScanError(f"expected {results} result bytes, got {len(raw)}")
        return raw

    def sample(self) -> int:
        """Read scan_data_out without shifting."""
        return self.board.get("data_out")

    # -- primitives ----------------------------------------------------------
    def update(self) -> None:
        """UPDATE: chain contents -> static_* latches (pulse load_chip)."""
        self._transfer(*self._op_update(self.board.c_value))

    def capture(self) -> None:
        """CAPTURE: live chip state -> scan chain (destroys chain contents).

        Same sequence as the load_chain task in test_scan.sv: raise
        load_chain, clock one phi / phi_bar pair, drop load_chain.
        """
        self._transfer(*self._op_capture(self.board.c_value))

    def toggle_scan_id(self) -> None:
        """Flip scan_id. The selected group acts on either edge."""
        self.set_scan_id(self.scan_id ^ 1)

    def set_scan_id(self, level: int) -> None:
        self.scan_id = 1 if level else 0
        self.board.set(scan_id=self.scan_id)

    def shift_bits(self, bits: list[int]) -> None:
        """Shift `bits` in, bits[0] first. Does not UPDATE."""
        if bits:
            self._transfer(*self._op_shift(self.board.c_value, bits))

    def shift_and_sample(self, bits_out: list[int]) -> list[int]:
        """Shift `bits_out` in while sampling scan_data_out.

        Sample BEFORE each shift: the bit currently presented at data_out is
        the one you want; shifting first would lose it.
        Returns one sampled bit per element of `bits_out`.
        """
        sampled: list[int] = []
        c = self.board.c_value
        for start in range(0, len(bits_out), BITS_PER_CHUNK):
            chunk = bits_out[start:start + BITS_PER_CHUNK]
            cmd, c = self._op_shift(c, chunk, sample=True)
            raw = self._transfer(cmd, c, results=len(chunk))
            sampled += [(byte >> C_DATA_OUT) & 1 for byte in raw]
        return sampled

    # -- chain-level operations ---------------------------------------------
    def write_chain(self, bits: list[int], update: bool = True) -> None:
        """WRITE = shift the whole chain in, then UPDATE."""
        if len(bits) != self.length:
            raise ScanError(f"got {len(bits)} bits, chain length is "
                            f"{self.length}")
        self._log(f"writing {self.length} bits: {bits_to_str(bits)}")
        self.shift_bits(bits)
        if update:
            self.update()
            self._log("load_chip pulsed (chain -> chip)")

    def read_chain(self, capture: bool = True,
                   shift_in: list[int] | None = None) -> list[int]:
        """READ = CAPTURE, then shift the whole chain out.

        `shift_in` is what gets shifted in behind the data (zeros by default).
        That overwrites the chain, but not the static_* latches: those only
        change on UPDATE.
        """
        if capture:
            self.capture()
            self._log("captured (chip -> chain)")
        bits = self.shift_and_sample(shift_in or [0] * self.length)
        self._log(f"read    {self.length} bits: {bits_to_str(bits)}")
        return bits

    # -- bring-up helpers ----------------------------------------------------
    def detect_length(self, max_length: int = 512) -> int:
        """Measure the chain length by walking a single 1 through it.

        Flush the chain with zeros, push one 1, then count shifts until it
        appears at scan_data_out.  Run this before trusting any bit map --
        it validates the wiring, the polarity of phi/phi_bar and your pin map
        all at once.
        """
        self._log(f"flushing chain with {max_length} zeros")
        self.shift_bits([0] * max_length)
        if self.sample() != 0:
            raise ScanError(
                "scan_data_out is still 1 after flushing the chain with "
                "zeros -- the shift path is broken, or C5 is being driven.")
        self._log("walking a single 1 through the chain ...")
        self.shift_bits([1])                       # one bit pushed
        for pushed in range(1, max_length + 1):
            if self.sample() == 1:
                self._log(f"chain length = {pushed}")
                return pushed
            self.shift_bits([0])                   # push one more
        raise ScanError(
            f"no 1 arrived at scan_data_out within {max_length} shifts.\n"
            f"  Check: pin map, phi/phi_bar polarity, that the block is "
            f"powered, and that C5 is not being driven by the FT232H.")

    def integrity_test(self, walking: bool = False) -> bool:
        """Write patterns and read them straight back (no capture in between).

        This exercises the shift path only, so it is valid with the chip held
        in reset.  Catches stuck-at bits, shorted neighbours and off-by-one
        errors in your bit map.  `walking=True` adds a walking-1 and walking-0
        sweep over every bit position (2*N round trips -- slow but thorough).
        """
        n = self.length
        cases = [
            ("all zeros", [0] * n),
            ("all ones", [1] * n),
            ("0xA5 repeat", [(0xA5 >> (i % 8)) & 1 for i in range(n)]),
            ("alternating", [i % 2 for i in range(n)]),
        ]
        if walking:
            for i in range(n):
                cases.append((f"walking 1 @ {i}",
                              [1 if j == i else 0 for j in range(n)]))
            for i in range(n):
                cases.append((f"walking 0 @ {i}",
                              [0 if j == i else 1 for j in range(n)]))
        ok = True
        for name, bits in cases:
            if self._round_trip(name, bits):
                self._log(f"PASS {name}")
            else:
                ok = False
        return ok

    def _round_trip(self, name: str, bits: list[int]) -> bool:
        self.shift_bits(bits)                       # no UPDATE: chain only
        got = self.shift_and_sample([0] * self.length)
        # After shifting, chip bit i holds bits[i]; bit 0 comes out first.
        if got == bits:
            return True
        diff = [i for i, (a, b) in enumerate(zip(bits, got)) if a != b]
        print(f"  FAIL {name}: {len(diff)} bit(s) differ at {diff[:16]}"
              f"{' ...' if len(diff) > 16 else ''}")
        print(f"       wrote {bits_to_str(bits)}")
        print(f"       read  {bits_to_str(got)}")
        return False


# ---------------------------------------------------------------------------
# The course's scan transactions (test_scan.sv), on top of the chain
# ---------------------------------------------------------------------------
# static_addr[19:18] selects the target (group_mux.sv)
GROUP_A, GROUP_B, GROUP_C, GROUP_CLK = 0, 1, 2, 3


def make_addr(group: int, offset: int = 0, register: bool = False) -> int:
    """Build a 20-bit static_addr.

    [19:18] group (0..2 = groups A..C, 3 = clock generator)
    [11]    0 = SRAM, 1 = control/status registers (mem_reg_mux.sv)
    [10:0]  SRAM word address
    """
    if not 0 <= group <= 3:
        raise ScanError(f"group must be 0..3, got {group}")
    if not 0 <= offset < (1 << 11):
        raise ScanError(f"offset must fit in 11 bits, got {offset}")
    return (group << 18) | ((1 if register else 0) << 11) | offset


class ScanBus:
    """Read and write the chip through the scan chain, like test_scan.sv.

    Needs a verified ScanMap for the 87-bit frame (maps/block_scan.txt).
    Group transactions need the target running: rst_n released and a clock,
    because the group interface (rwctr / syn_pulse_gen) is synchronous.
    Clock-generator writes (group 3) are pure latches and work in reset.

    Each access is compiled into ONE USB transfer (plus one read for reads).
    After UPDATE and after each scan_id edge the pins are held for settle_us
    inside the transfer, for the group's 2-flop scan_id synchronizer and the
    access itself: 5 us is >100 chip clocks even at the slowest clock config
    (23.5 MHz measured).  settle_s > 0 selects the original step-by-step
    sequence with host sleeps instead (one USB write per step).
    """

    def __init__(self, scan: Scan, smap, settle_s: float = 0.0,
                 settle_us: float = 5.0):
        smap.require_verified()
        if smap.length != scan.length:
            raise ScanError(f"map is {smap.length} bits, chain is "
                            f"{scan.length}")
        if scan.length > BITS_PER_CHUNK:
            raise ScanError(f"chain longer than {BITS_PER_CHUNK} bits")
        self.scan = scan
        self.smap = smap
        self.settle_s = settle_s
        self.settle_us = settle_us

    def frame(self, wen=0, ren=0, addr=0, wdata=0) -> list[int]:
        return self.smap.build(static_wen=wen, static_ren=ren,
                               static_addr=addr, static_wdata=wdata)

    def decode(self, bits: list[int]) -> dict:
        return {name: self.smap.get(bits, name) for name in self.smap.order}

    # -- compiled accesses ---------------------------------------------------
    def _compile_write(self, c: int, level: int, addr: int,
                       data: int, mark_d: int | None = None
                       ) -> tuple[bytes, int, int]:
        """Groups A..C: shift wen=1 + addr + data, UPDATE, toggle scan_id.
        Clock generator: scan_id = 0, shift, UPDATE, pulse scan_id 0->1->0.

        mark_d: if given, an ADBUS byte (0x80) written in the same stream
        just before the scan_id edge that commits the write, e.g. to raise
        the scope trigger exactly when the chip sees the write."""
        s, cmd = self.scan, bytearray()

        def add(step):
            nonlocal c
            part, c = step(c)
            cmd.extend(part)

        clock_target = addr >> 18 == GROUP_CLK
        if clock_target:
            add(lambda c: s._op_scan_id(c, 0))
        add(lambda c: s._op_shift(c, self.frame(wen=1, addr=addr, wdata=data)))
        add(s._op_update)
        add(lambda c: s._op_delay(c, self.settle_us))
        if mark_d is not None:
            cmd.extend(bytes([0x80, mark_d & 0xFF, D_DIR]))
        if clock_target:
            add(lambda c: s._op_scan_id(c, 1))
            add(lambda c: s._op_delay(c, self.settle_us))
            add(lambda c: s._op_scan_id(c, 0))
            level = 0
        else:
            level ^= 1
            add(lambda c: s._op_scan_id(c, level))
        add(lambda c: s._op_delay(c, self.settle_us))
        return bytes(cmd), c, level

    def _compile_read(self, c: int, level: int,
                      addr: int) -> tuple[bytes, int, int]:
        """shift ren=1 + addr, UPDATE, toggle scan_id (not for the clock
        generator), CAPTURE, then shift the frame back in while sampling the
        result out (len(frame) result bytes)."""
        s, cmd, frame = self.scan, bytearray(), self.frame(ren=1, addr=addr)

        def add(step):
            nonlocal c
            part, c = step(c)
            cmd.extend(part)

        add(lambda c: s._op_shift(c, frame))
        add(s._op_update)
        add(lambda c: s._op_delay(c, self.settle_us))
        if addr >> 18 != GROUP_CLK:
            level ^= 1
            add(lambda c: s._op_scan_id(c, level))
            add(lambda c: s._op_delay(c, self.settle_us))
        add(s._op_capture)
        add(lambda c: s._op_shift(c, frame, sample=True))
        return bytes(cmd), c, level

    def _decode_result(self, raw: bytes) -> tuple[int, int]:
        fields = self.decode([(b >> C_DATA_OUT) & 1 for b in raw])
        return fields["static_rdata"], fields["static_ready"]

    def write(self, addr: int, data: int, trigger: bool = False) -> None:
        """write_stuff / write_clk from the chip testbench (one USB write).

        trigger=True raises the trigger pin (D6) inside the same transfer,
        right before the commit edge, so a scope edge lines up with the
        moment the write takes effect (USB latency does not move it).  The
        caller lowers it again with board.set(trigger=0)."""
        s = self.scan
        if self.settle_s > 0:
            if trigger:
                raise ScanError("trigger=True needs the compiled write path")
            return self._write_stepwise(addr, data)
        mark_d = (s.board.d_value | (1 << D_TRIGGER)) if trigger else None
        cmd, c, level = self._compile_write(s.board.c_value, s.scan_id,
                                            addr, data, mark_d)
        s._transfer(cmd, c)
        s.scan_id = level
        if trigger:
            s.board.adopt_d(mark_d)

    def write_many(self, items, max_bytes: int = 65536) -> None:
        """Several writes [(addr, data), ...] in as few USB writes as possible.
        Writes return nothing, so the FT232H just streams them back to back."""
        if self.settle_s > 0:
            for addr, data in items:
                self._write_stepwise(addr, data)
            return
        s = self.scan
        c, level, cmd = s.board.c_value, s.scan_id, bytearray()
        for addr, data in items:
            part, c, level = self._compile_write(c, level, addr, data)
            cmd += part
            if len(cmd) >= max_bytes:
                s._transfer(bytes(cmd), c)
                s.scan_id, cmd = level, bytearray()
        if cmd:
            s._transfer(bytes(cmd), c)
            s.scan_id = level

    def read(self, addr: int) -> tuple[int, int]:
        """read_stuff. Returns (static_rdata, static_ready)."""
        if self.settle_s > 0:
            return self._read_stepwise(addr)
        return self.read_many([addr])[0]

    def read_many(self, addrs) -> list[tuple[int, int]]:
        """Several reads, as many per USB round trip as fit in BITS_PER_CHUNK
        result bytes (5 for the 87-bit chain). Returns [(rdata, ready), ...]."""
        if self.settle_s > 0:
            return [self._read_stepwise(a) for a in addrs]
        s, n = self.scan, self.scan.length
        per = max(1, BITS_PER_CHUNK // n)
        out = []
        addrs = list(addrs)
        for i in range(0, len(addrs), per):
            group = addrs[i:i + per]
            c, level, cmd = s.board.c_value, s.scan_id, bytearray()
            for addr in group:
                part, c, level = self._compile_read(c, level, addr)
                cmd += part
            raw = s._transfer(bytes(cmd), c, results=n * len(group))
            s.scan_id = level
            out += [self._decode_result(raw[k * n:(k + 1) * n]) for k in range(len(group))]
        return out

    def _write_stepwise(self, addr: int, data: int) -> None:
        clock_target = addr >> 18 == GROUP_CLK
        if clock_target:
            self.scan.set_scan_id(0)
        self.scan.shift_bits(self.frame(wen=1, addr=addr, wdata=data))
        self.scan.update()
        time.sleep(self.settle_s)
        if clock_target:
            self.scan.set_scan_id(1)
            time.sleep(self.settle_s)
            self.scan.set_scan_id(0)
        else:
            self.scan.toggle_scan_id()
        time.sleep(self.settle_s)

    def read(self, addr: int) -> tuple[int, int]:
        """read_stuff: shift ren=1 + addr, UPDATE, toggle scan_id, CAPTURE,
        shift out. Returns (static_rdata, static_ready)."""
        if self.settle_s > 0:
            return self._read_stepwise(addr)
        s, frame = self.scan, self.frame(ren=1, addr=addr)
        c, cmd = s.board.c_value, b""
        for step in (lambda c: s._op_shift(c, frame), s._op_update,
                     lambda c: s._op_delay(c, self.settle_us)):
            part, c = step(c)
            cmd += part
        level = s.scan_id
        if addr >> 18 != GROUP_CLK:
            level ^= 1
            for step in (lambda c: s._op_scan_id(c, level),
                         lambda c: s._op_delay(c, self.settle_us)):
                part, c = step(c)
                cmd += part
        # CAPTURE, then shift the frame back in while reading the result out
        for step in (s._op_capture, lambda c: s._op_shift(c, frame, sample=True)):
            part, c = step(c)
            cmd += part
        raw = s._transfer(cmd, c, results=len(frame))
        s.scan_id = level
        fields = self.decode([(b >> C_DATA_OUT) & 1 for b in raw])
        return fields["static_rdata"], fields["static_ready"]

    def _read_stepwise(self, addr: int) -> tuple[int, int]:
        cmd = self.frame(ren=1, addr=addr)
        self.scan.shift_bits(cmd)
        self.scan.update()
        time.sleep(self.settle_s)
        if addr >> 18 != GROUP_CLK:
            self.scan.toggle_scan_id()
            time.sleep(self.settle_s)
        fields = self.decode(self.scan.read_chain(shift_in=cmd))
        return fields["static_rdata"], fields["static_ready"]

    # -- convenience -------------------------------------------------------
    def write_clk_config(self, value: int) -> None:
        """write_clk: static_config_clk <= value (osc_sel [1:0], div_sel [4:2])."""
        self.write(make_addr(GROUP_CLK), value)

    def read_clk_config(self) -> int:
        rdata, ready = self.read(make_addr(GROUP_CLK))
        if not ready:
            raise ScanError("clock-generator read returned ready=0")
        return rdata

    def sram_write(self, word: int, data: int, group: int = GROUP_A) -> None:
        self.write(make_addr(group, word), data)

    def sram_read(self, word: int, group: int = GROUP_A) -> int:
        rdata, ready = self.read(make_addr(group, word))
        if not ready:
            raise ScanError(f"SRAM read of word {word} returned ready=0 "
                            f"(is the target clocked and out of reset?)")
        return rdata


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def bits_to_str(bits: list[int]) -> str:
    s = "".join(str(b) for b in bits)
    return s if len(s) <= 96 else s[:48] + "..." + s[-48:]


def int_to_bits(value: int, width: int) -> list[int]:
    """LSB-first bit list: bits[i] = bit i of value, the chain's order."""
    return [(value >> i) & 1 for i in range(width)]


def bits_to_int(bits: list[int]) -> int:
    """Inverse of int_to_bits (bits[0] is the LSB)."""
    out = 0
    for i, b in enumerate(bits):
        out |= (1 if b else 0) << i
    return out
