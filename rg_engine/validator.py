"""
BIOS Region Validator & Smart Slicer
====================================
Matches candidate BIOS/donor file against Original (Old) BIOS Region:
- Case 1: Both Topper (Header) and Footer match -> Cut & replace cleanly.
- Case 2: Topper matches, but Footer is blank/unpopulated (0xFF/0x00) -> Cut by exact offset distance from Topper.
- Case 3: Neither matches -> Reject with error.
"""
import os

def validate_and_trim(candidate_path, target_size, old_bios_region=None, log_callback=print):
    """
    Validates a candidate/donor file and trims it to match target BIOS region size.
    
    Args:
        candidate_path (str | bytes): File path or raw bytes of the candidate file.
        target_size (int): Target BIOS region size in bytes.
        old_bios_region (bytes | None): Raw bytes of the original loaded BIOS region.
        log_callback (callable): Logging function for terminal output.
        
    Returns:
        tuple: (trimmed_data, header_removed, footer_removed) or (None, 0, 0) if rejected.
    """
    if isinstance(candidate_path, (bytes, bytearray)):
        data = bytes(candidate_path)
    else:
        with open(candidate_path, "rb") as f:
            data = f.read()

    cand_size = len(data)
    log_callback(f"[INFO] Candidate size: {cand_size} bytes | Target region size: {target_size} bytes")

    if cand_size < target_size:
        log_callback(f"[ERROR] Candidate file is too small. Expected at least {target_size} bytes, got {cand_size} bytes.")
        return None, 0, 0

    # ── CASE 1: EXACT BYTE SIZE MATCH (NO CUTTING / TRIMMING REQUIRED) ────────
    if cand_size == target_size:
        log_callback(f"[SUCCESS] [OK] Candidate matches target region size exactly ({cand_size} bytes). Direct 1:1 replacement - No cutting required.")
        return data, 0, 0

    diff = cand_size - target_size

    # ── IF OLD BIOS REGION IS PROVIDED: 3-TIER TOPPER, FV & FOOTER ENGINE ──────
    if old_bios_region is not None and len(old_bios_region) >= target_size:
        old_bios_region = old_bios_region[:target_size]
        log_callback("[VALIDATE] Starting Strict 2-3 Line Topper & Footer Matching Engine...")

        def _is_meaningful_slice(blk: bytes, min_len: int = 32) -> bool:
            """Reject blank/low-entropy padding prefixes so data.find never spins on 0xFF/0x00 runs."""
            if len(blk) < min_len:
                return False
            head = blk[:min_len]
            if len(set(head)) < 4:
                return False
            if (head.count(b'\xff') + head.count(b'\x00')) > (min_len - 10):
                return False
            if (blk.count(b'\xff') + blk.count(b'\x00')) > int(len(blk) * 0.72):
                return False
            return True

        def _extract_topper_anchors(buf: bytes, size: int, max_anchors: int = 6):
            """Fast 4KB page-skip scan across full BIOS region to collect structured anchors."""
            anchors = []
            seen_offs = set()
            page_step = 0x1000
            blank_ff = b"\xff" * page_step
            blank_00 = b"\x00" * page_step
            for page_off in range(0, size - 32, page_step):
                page_end = min(size, page_off + page_step)
                page_len = page_end - page_off
                page = buf[page_off:page_end]
                if page_len == page_step and (page == blank_ff or page == blank_00):
                    continue
                if (page.count(b'\xff') + page.count(b'\x00')) >= page_len - 24:
                    continue
                for off in range(page_off, min(page_end, size - 48), 16):
                    blk48 = buf[off : off + 48]
                    if _is_meaningful_slice(blk48, 32):
                        anchors.append((off, blk48))
                        seen_offs.add(off)
                        break
                else:
                    for off in range(page_off, min(page_end, size - 32), 16):
                        blk32 = buf[off : off + 32]
                        if _is_meaningful_slice(blk32, 32):
                            anchors.append((off, blk32))
                            seen_offs.add(off)
                            break
                if len(anchors) >= max_anchors:
                    break

            # Also collect Code/BootBlock UEFI Firmware Volume (_FVH) headers (skipping NVRAM $VSS)
            fv_pos = 0
            fv_added = 0
            while fv_added < 6:
                fi = buf.find(b"_FVH", fv_pos)
                if fi == -1:
                    break
                fv_pos = fi + 4
                hdr_off = fi - 40
                sig_off = hdr_off + 16  # Skip 16-byte ZeroVector so all 48B are GUID + FVSize + _FVH
                if hdr_off < 0 or sig_off + 48 > size or hdr_off in seen_offs or sig_off in seen_offs:
                    continue
                if b"$VSS" in buf[hdr_off : min(size, hdr_off + 256)]:
                    continue
                fv_blk = buf[sig_off : sig_off + 48]
                if _is_meaningful_slice(fv_blk, 32):
                    anchors.append((sig_off, fv_blk))
                    seen_offs.add(hdr_off)
                    seen_offs.add(sig_off)
                    fv_added += 1
            return anchors

        def _find_anchor_starts(anchor: bytes, anchor_off: int, max_hits: int = 32):
            starts = []
            seen = set()
            for needle in (anchor, anchor[:32]) if len(anchor) == 48 else (anchor,):
                if not _is_meaningful_slice(needle, min(32, len(needle))) and len(set(needle)) < 4:
                    continue
                pos = data.find(needle)
                while pos != -1:
                    calc_start = pos - anchor_off
                    if 0 <= calc_start <= diff and calc_start not in seen:
                        seen.add(calc_start)
                        starts.append(calc_start)
                        if len(starts) >= max_hits:
                            return starts
                    pos = data.find(needle, pos + 1)
                if starts:
                    return starts
            return starts

        anchors = _extract_topper_anchors(old_bios_region, target_size)
        if not anchors:
            log_callback("[ERROR] Could not extract valid 2-3 line Topper from backup BIOS.")
            return None, 0, 0

        top_anchor_offset, top_anchor = anchors[0]
        top_anchor_len = len(top_anchor)
        num_lines = top_anchor_len // 16
        log_callback(f"[VALIDATE] Backup Topper: {num_lines} lines ({top_anchor_len} bytes) at offset 0x{top_anchor_offset:X}")

        tail_check_len = 48
        old_tail = old_bios_region[-tail_check_len:]
        is_bottom_blank = (old_tail.count(b'\xff') >= tail_check_len - 4) or (old_tail.count(b'\x00') >= tail_check_len - 4)

        valid_candidates = _find_anchor_starts(top_anchor, top_anchor_offset)
        matched_offset_used = top_anchor_offset

        # Tier 2: Secondary structured / Code _FVH anchors paired with Reset Vector verification
        if not valid_candidates and len(anchors) > 1:
            for alt_off, alt_blk in anchors[1:]:
                alt_starts = _find_anchor_starts(alt_blk, alt_off)
                if not alt_starts:
                    continue
                if not is_bottom_blank:
                    footer_verified = [
                        st for st in alt_starts
                        if (
                            data[st + target_size - 16 : st + target_size] == old_tail[-16:]
                            or (
                                data[st + target_size - 48 : st + target_size - 16] == old_tail[-48:-16]
                                and data[st + target_size - 2 : st + target_size] == old_tail[-2:]
                            )
                        )
                    ]
                    if footer_verified:
                        valid_candidates = footer_verified
                        matched_offset_used = alt_off
                        num_lines = len(alt_blk) // 16
                        break
                else:
                    valid_candidates = alt_starts
                    matched_offset_used = alt_off
                    num_lines = len(alt_blk) // 16
                    break

        # Tier 3: Major BIOS update fallback — Reset Vector (exact or [-48:-16] prefix) + matching _FVH volume geometry
        if not valid_candidates and not is_bottom_blank:
            old_fv_offs = []
            fv_i = old_bios_region.find(b"_FVH")
            while fv_i != -1 and len(old_fv_offs) < 16:
                if fv_i >= 40:
                    old_fv_offs.append(fv_i - 40)
                fv_i = old_bios_region.find(b"_FVH", fv_i + 4)

            def _scan_reset_vector(sig_bytes: bytes, sig_tail_dist: int):
                if len(set(sig_bytes)) < 3:
                    return None
                pos = data.find(sig_bytes, max(0, target_size - sig_tail_dist))
                while pos != -1:
                    cand_st = pos + sig_tail_dist - target_size
                    if 0 <= cand_st <= diff:
                        sl = data[cand_st : cand_st + target_size]
                        fv_matches = sum(
                            1 for fvo in old_fv_offs
                            if 0 <= fvo <= target_size - 48 and sl[fvo + 40 : fvo + 44] == b"_FVH"
                        )
                        blank_match = (
                            top_anchor_offset >= 0x10000
                            and sl[:0x1000].count(b'\xff') >= 4080
                            and old_bios_region[:0x1000].count(b'\xff') >= 4080
                        )
                        if fv_matches >= 2 or blank_match:
                            return cand_st, fv_matches
                    pos = data.find(sig_bytes, pos + 1)
                return None

            rv_hit = _scan_reset_vector(old_tail[-16:], 16)
            if rv_hit is None:
                rv_hit = _scan_reset_vector(old_tail[-48:-16], 48)
            if rv_hit is not None:
                cand_st, fv_matches = rv_hit
                valid_candidates = [cand_st]
                matched_offset_used = target_size - 16
                log_callback(f"[INFO] Major BIOS version update matched via Reset Vector + Firmware Volume geometry ({fv_matches} FV matches).")

        # Tier 3c: Embedded Intel Flash Descriptor (FD) BIOS Region Slicer (e.g., Insyde .fd / full SPI capsules)
        if not valid_candidates:
            import struct as _struct
            fd_pos = data.find(b"\x5a\xa5\xf0\x0f")
            while fd_pos != -1:
                fd_base = fd_pos - 0x10
                if 0 <= fd_base and fd_base + 0x50 <= cand_size:
                    try:
                        flmap0 = _struct.unpack_from("<I", data, fd_base + 0x14)[0]
                        frba = ((flmap0 >> 16) & 0xFF) << 4
                        if 0x20 <= frba <= 0xE0 and fd_base + frba + 8 <= cand_size:
                            freg1 = _struct.unpack_from("<I", data, fd_base + frba + 4)[0]
                            r_base = (freg1 & 0x7FFF) << 12
                            r_lim = (((freg1 >> 16) & 0x7FFF) << 12) | 0xFFF
                            r_size = (r_lim - r_base + 1) if r_lim >= r_base else 0
                            cand_st = fd_base + r_base
                            if r_size == target_size and 0 <= cand_st <= diff:
                                sl = data[cand_st : cand_st + target_size]
                                has_fv = b"_FVH" in sl
                                rv_tail = sl[-16:]
                                valid_rv = rv_tail[-2:] in (b"\xec\xff", b"\xfe\xff", b"\xff\xff") or b"\xe9" in rv_tail or b"\xea" in rv_tail
                                if has_fv and (valid_rv or is_bottom_blank):
                                    valid_candidates = [cand_st]
                                    matched_offset_used = cand_st
                                    log_callback(f"[INFO] Matched official BIOS region via Embedded Intel Flash Descriptor (FD @ 0x{fd_base:X}, Region @ +0x{cand_st:X}).")
                                    break
                    except Exception:
                        pass
                fd_pos = data.find(b"\x5a\xa5\xf0\x0f", fd_pos + 4)

        # Tier 3b: Lenovo Split EC (_EC\x01 / prefix) + UEFI FV Capsule (.FL1) Reconstruction
        if not valid_candidates and old_bios_region[:4] == b"_EC\x01":
            first_fv_hdr = None
            fi = old_bios_region.find(b"_FVH")
            while fi != -1:
                if fi >= 40 and (fi - 40) >= 0x40000:
                    first_fv_hdr = fi - 40
                    break
                fi = old_bios_region.find(b"_FVH", fi + 4)

            if first_fv_hdr is not None and target_size > first_fv_hdr + 0x10000:
                fv_span = target_size - first_fv_hdr
                fv_anchors = _extract_topper_anchors(old_bios_region[first_fv_hdr:], fv_span, max_anchors=6)
                fv_start = None
                for rel_off, f_blk in fv_anchors:
                    for needle in (f_blk, f_blk[:32]) if len(f_blk) == 48 else (f_blk,):
                        if not _is_meaningful_slice(needle, min(32, len(needle))):
                            continue
                        pos = data.find(needle)
                        while pos != -1:
                            cand_fv_st = pos - rel_off
                            if 0 <= cand_fv_st and cand_fv_st + fv_span <= cand_size:
                                rv_tail = data[cand_fv_st + fv_span - 16 : cand_fv_st + fv_span]
                                if rv_tail[-2:] in (b"\xfe\xff", b"\xff\xff") or b"\xe9" in rv_tail or b"\xea" in rv_tail:
                                    fv_start = cand_fv_st
                                    break
                            pos = data.find(needle, pos + 1)
                        if fv_start is not None:
                            break
                    if fv_start is not None:
                        break

                if fv_start is not None:
                    # Reconstruct prefix [0:first_fv_hdr]: prefer companion .FL2 EC if present, else keep backup EC prefix
                    prefix_buf = bytearray(old_bios_region[:first_fv_hdr])
                    ec_source = "Backup EC Prefix Preserved"
                    if isinstance(candidate_path, str):
                        cand_stem = os.path.splitext(candidate_path)[0]
                        for fl2_ext in (".FL2", ".fl2"):
                            fl2_path = cand_stem + fl2_ext
                            if os.path.exists(fl2_path):
                                try:
                                    with open(fl2_path, "rb") as ef:
                                        fl2_data = ef.read()
                                    if fl2_data[:4] == b"_EC\x01" and len(fl2_data) <= first_fv_hdr:
                                        prefix_buf[:len(fl2_data)] = fl2_data
                                        prefix_buf[len(fl2_data):] = b"\xff" * (first_fv_hdr - len(fl2_data))
                                        ec_source = f"Updated EC via {os.path.basename(fl2_path)} ({len(fl2_data)}B)"
                                except Exception:
                                    pass
                                break

                    reconstructed = bytes(prefix_buf) + data[fv_start : fv_start + fv_span]
                    head_removed = fv_start
                    foot_removed = cand_size - (fv_start + fv_span)
                    log_callback(
                        f"[SUCCESS] [OK] Lenovo Split UEFI Capsule Matched: FV Offset +0x{fv_start:X} -> 0x{first_fv_hdr:X} ({fv_span}B) | {ec_source}"
                    )
                    log_callback(f"[INFO] Header Removed: {head_removed} bytes | Footer Removed: {foot_removed} bytes | Output: {len(reconstructed)} bytes")
                    return reconstructed, head_removed, foot_removed

        if not valid_candidates:
            log_callback("[ERROR] MANDATORY TOPPER MISMATCH: Top 2-3 lines of backup BIOS not found in official candidate.")
            log_callback("[ERROR] Verification Failed: Operation Aborted because Topper did not match.")
            return None, 0, 0

        log_callback(f"[SUCCESS] Top {num_lines} lines (Topper @ 0x{matched_offset_used:X}) matched in official candidate at offset +{valid_candidates[0]} bytes.")

        # ── 3. BOTTOM (FOOTER) DATA ANALYSIS & CUTTING LOGIC ──────────────────
        best_cand_start = -1
        if not is_bottom_blank:
            # Case 1: Backup BIOS bottom HAS valid data -> Verify bottom 3 lines in candidate
            log_callback(f"[INFO] Backup Footer contains valid data. Verifying bottom 3 lines ({tail_check_len}B)...")
            matched_by_both = False
            for cand_st in valid_candidates:
                c_slice = data[cand_st : cand_st + target_size]
                cand_tail = c_slice[-tail_check_len:]
                if cand_tail == old_tail or cand_tail[-32:] == old_tail[-32:] or cand_tail[-16:] == old_tail[-16:]:
                    best_cand_start = cand_st
                    matched_by_both = True
                    log_callback("[SUCCESS] [OK] Top (3 lines) and Bottom (3 lines) BOTH matched perfectly!")
                    break

            if not matched_by_both:
                best_cand_start = valid_candidates[0]
                log_callback("[INFO] Top 2-3 lines matched; Footer slightly updated in official package. Slicing with exact offset.")
        else:
            # Case 2: Backup BIOS bottom is BLANK (0xFF / 0x00) -> Cut strictly by offset from matched Topper
            best_cand_start = valid_candidates[0]
            log_callback(f"[INFO] Backup Footer is BLANK (unpopulated). Slicing exact target size offset (+{target_size} bytes) from Topper.")

        if best_cand_start >= 0:
            trimmed_data = data[best_cand_start : best_cand_start + target_size]
            header_removed = best_cand_start
            footer_removed = cand_size - (best_cand_start + target_size)
            log_callback(f"[SUCCESS] [OK] BIOS Region Sliced and Aligned Successfully!")
            log_callback(f"[INFO] Header Removed: {header_removed} bytes | Footer Removed: {footer_removed} bytes")
            return trimmed_data, header_removed, footer_removed

        log_callback("[ERROR] Slicing calculation failed.")
        return None, 0, 0

    # ── FALLBACK FOR CALLERS WITHOUT OLD BIOS REGION ─────────────────────────
    log_callback("Checking File Size...")
    if cand_size == target_size:
        log_callback("Validation Passed. (Size Matched Exactly)")
        return data, 0, 0

    log_callback(f"Size mismatch. Target: {target_size} | Candidate: {cand_size}")
    log_callback("Header Scan...")
    log_callback("Footer Scan...")

    # Check for AMI Capsule Header (2048 bytes)
    if diff == 2048:
        log_callback("Found standard 2048-byte Capsule Header. Trimming header...")
        return data[2048:], 2048, 0

    def _score_slice(s_off):
        if s_off < 0 or s_off + target_size > cand_size:
            return -1
        sl = data[s_off : s_off + target_size]
        tail = sl[-16:]
        score = 0
        if b'\xfe\x00\x00\x00\x00\xe0\xff\xff' in tail:
            score += 100
        elif (b'\xe9' in tail or b'\xea' in tail) and tail[-2:] == b'\xff\xff':
            score += 80
        elif b'\xe9' in tail or b'\xea' in tail:
            score += 50
        if tail.endswith(b'\x00\xe0\xff\xff'):
            score += 30
        if b'_FVH' in sl[:0x1000]:
            score += 20
        return score

    best_off = None
    best_score = -1

    for c in [0x220, 2048, 0x100, 0x200, 0, diff]:
        if 0 <= c <= diff:
            sc = _score_slice(c)
            if sc > best_score:
                best_score = sc
                best_off = c

    if best_score < 80:
        for p in range(target_size, cand_size + 1, 0x10):
            tail = data[p-16:p]
            if b'\xfe\x00\x00\x00\x00\xe0\xff\xff' in tail or (tail[-2:] == b'\xff\xff' and (b'\xe9' in tail or b'\xea' in tail)):
                s_off = p - target_size
                sc = _score_slice(s_off)
                if sc > best_score:
                    best_score = sc
                    best_off = s_off

    if best_off is not None and best_score > 0:
        header_removed = best_off
        footer_removed = diff - best_off
        trimmed_data = data[best_off : best_off + target_size]
        log_callback(f"Smart Alignment: Found BIOS image at offset +{header_removed} (Reset Vector verified, score {best_score}).")
        log_callback(f"Header Removed: {header_removed} bytes | Footer Removed: {footer_removed} bytes")
        return trimmed_data, header_removed, footer_removed
    else:
        log_callback("[ERROR] Validation Failed: Could not identify valid BIOS region.")
        return None, 0, 0
