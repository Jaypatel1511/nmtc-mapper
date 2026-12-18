"""@live gates — download and parse the REAL Treasury OZ 2.0 file (0.6.0).

Network-bound and deselected in CI (`-m "not live"`). Run locally with:

    pytest tests/test_live_oz2_file.py -m live -v

Not skip-marked: these run whenever `live` is selected, and never otherwise.

WHY THE FIGURE GATE LIVES HERE. Every OZ 2.0 count this release publishes is
asserted against the file at test time, not typed. The offline half of that gate
(`test_no_oz2_figure_is_hand_typed`) checks that every figure in the README and
the CHANGELOG appears in ONE manifest; this module checks that manifest against
Treasury's bytes. Neither half alone is worth anything — prose agreeing with a
hand-written manifest certifies nothing, and a manifest agreeing with reality
does not stop the prose drifting from it. The seam is stated rather than hidden.
"""
import hashlib

import pytest

from nmtcmapper.data.loader import load_oz2_table, download_oz2_file
from nmtcmapper.data.schema import (
    OZ2_SHA256, OZ2_TRACT_BINDING, TRACT_SCHEME_COG_PLANNING_REGION,
    CT_COG_COUNTY_PREFIXES,
)
from tests.test_oz2 import (
    SPECIMENS, REAL_INELIGIBLE_RURAL, REAL_INELIGIBLE_NOINPUT,
    REAL_CT_LEGACY_ABSENT, OZ2_PUBLISHED_FIGURES,
)

pytestmark = pytest.mark.live


@pytest.fixture(scope="module")
def live_oz2(tmp_path_factory):
    """Treasury's March file, FORCE-downloaded into a temp cache dir (0.6.2).
    A warm ~/.nmtcmapper cache must never stand in for the URL: the 0.6.2 audit
    showed the March third of the Notice-figure manifest, and the digest gate
    below, passing with the network cut."""
    import nmtcmapper.data.loader as loader
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(loader, "CACHE_DIR", str(tmp_path_factory.mktemp("oz2-cold")))
        return load_oz2_table(force=True)


def test_the_pinned_digest_still_matches(tmp_path, monkeypatch): 
    """Treasury is EXPECTED to revise this file: its Appendix sheet is named
    `..._cor` and its OOXML dcterms:created (2026-04-06) is two weeks after the
    date in its own filename (03232026). This is not a load-time gate — a hard
    digest check would turn every future correction into a total outage — it is
    the gate that REPORTS a re-publish so the counts below can be re-derived
    deliberately rather than drifting.

    0.6.2: force=True into a temp cache dir. Before, this hashed the user's warm
    cache and passed with the network cut — it never looked at the URL."""
    import nmtcmapper.data.loader as loader
    monkeypatch.setattr(loader, "CACHE_DIR", str(tmp_path))
    path = download_oz2_file(force=True)
    assert path.parent == tmp_path
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    assert digest == OZ2_SHA256, (
        f"Treasury has re-published the OZ 2.0 file.\n"
        f"  pinned: {OZ2_SHA256}\n  live  : {digest}\n"
        f"Re-derive every OZ 2.0 figure before shipping anything that quotes one."
    )


def test_the_universe_and_both_flag_partitions(live_oz2):
    f = OZ2_PUBLISHED_FIGURES
    assert len(live_oz2) == f["oz2_universe"]
    elig = live_oz2["oz2_nomination_eligible"]
    assert int(elig.sum()) == f["oz2_eligible"]
    assert int((~elig).sum()) == f["oz2_ineligible"]
    rural = live_oz2["oz2_rural_area_qoz"]
    assert int((rural == True).sum()) == f["oz2_rural_eligible"]      # noqa: E712
    assert int((rural == False).sum()) == f["oz2_nonrural_eligible"]  # noqa: E712
    assert int(rural.isna().sum()) == f["oz2_ineligible"]


def test_the_rural_restriction_holds_across_the_whole_live_universe(live_oz2):
    """Not one specimen — every row. A rural answer exists if and only if the
    tract is an eligible LIC."""
    elig = live_oz2["oz2_nomination_eligible"]
    has_rural = live_oz2["oz2_rural_area_qoz"].notna()
    assert (has_rural == elig).all()


def test_no_ineligible_tract_leaks_a_rural_answer(live_oz2):
    """Treasury flags 20,377 INELIGIBLE tracts rural. This package reports none
    of them: its rural methodology determines rural status over eligible tracts
    only, and a populated column is not a published determination."""
    ineligible = live_oz2[~live_oz2["oz2_nomination_eligible"]]
    assert len(ineligible) == OZ2_PUBLISHED_FIGURES["oz2_ineligible"]
    assert ineligible["oz2_rural_area_qoz"].isna().all()


def test_the_no_inputs_population_is_what_the_release_documents(live_oz2):
    """The finding this release adds. Treasury published eligible_lic = 0 for
    tracts with NO poverty_rate and NO mfi_ratio at all."""
    f = OZ2_PUBLISHED_FIGURES
    miss = live_oz2["oz2_inputs_missing"]
    assert int(miss.sum()) == f["oz2_no_inputs"]
    # Every one of them is a published 0 — none is an eligible tract.
    assert int((miss & live_oz2["oz2_nomination_eligible"]).sum()) == 0


def test_the_no_inputs_sub_populations_are_derived_not_typed(live_oz2):
    """The three figures the 0.6.0 CHANGELOG quotes about the no-inputs finding.
    Derived here from Treasury's own cells and the CDFI Fund's own universe —
    the loader exposes only the combined flag, so the sub-populations are read
    back off the workbook rather than inferred from it."""
    import openpyxl
    from nmtcmapper.data.loader import download_oz2_file, load_eligibility_table
    from nmtcmapper.data.schema import OZ2_SHEET, OZ2_EXPECTED_HEADERS
    f = OZ2_PUBLISHED_FIGURES

    wb = openpyxl.load_workbook(download_oz2_file(), read_only=True, data_only=True)
    rows = wb[OZ2_SHEET].iter_rows(values_only=True)
    next(rows)
    I = {n: i for i, n in enumerate(OZ2_EXPECTED_HEADERS)}

    def blank(v):
        return v is None or (isinstance(v, str) and not v.strip())

    no_input, missing_mfi_eligible = [], 0
    for r in rows:
        if r[I["census_tract_number"]] is None:
            continue
        g = str(r[I["census_tract_number"]]).strip().zfill(11)
        if blank(r[I["mfi_ratio"]]) and r[I["eligible_lic"]] == 1:
            missing_mfi_eligible += 1
        if blank(r[I["poverty_rate"]]) and blank(r[I["mfi_ratio"]]):
            no_input.append(g)
    wb.close()

    assert len(no_input) == f["oz2_no_inputs"]
    # Treasury's convention: a MISSING mfi_ratio does not defeat eligibility.
    # This is the evidence that the 1,080 zeroes are zeroes only because nothing
    # at all was measurable, and it is why the status string separates them.
    assert missing_mfi_eligible == f["oz2_missing_mfi_but_eligible"]
    assert missing_mfi_eligible > 0

    nmtc = set(load_eligibility_table().index)
    assert len([g for g in no_input if g in nmtc]) == f["oz2_no_inputs_reachable"]
    ordinary = [g for g in no_input if not (g[5] == "9" and g[6] in "89")]
    assert len(ordinary) == f["oz2_no_inputs_ordinary_codes"]


def test_the_connecticut_figures_are_derived_not_typed(live_oz2):
    from nmtcmapper.data.loader import load_eligibility_table
    f = OZ2_PUBLISHED_FIGURES
    ct = [g for g in live_oz2.index if g.startswith("09")]
    assert len(ct) == f["oz2_ct_tracts"]
    assert int(live_oz2.loc[ct, "oz2_nomination_eligible"].sum()) == f["oz2_ct_eligible"]
    nmtc = load_eligibility_table()
    assert len([g for g in nmtc.index if g.startswith("09")]) == f["nmtc_ct_tracts"]


def test_the_rural_but_ineligible_population_is_derived_not_typed():
    """20,377 — the tracts Treasury flags rural that this package reports as
    None. Read from the workbook, since the loader deliberately discards the
    unrestricted flag rather than carrying it where a consumer could reach it."""
    import openpyxl
    from nmtcmapper.data.loader import download_oz2_file
    from nmtcmapper.data.schema import OZ2_SHEET, OZ2_EXPECTED_HEADERS
    wb = openpyxl.load_workbook(download_oz2_file(), read_only=True, data_only=True)
    rows = wb[OZ2_SHEET].iter_rows(values_only=True)
    next(rows)
    I = {n: i for i, n in enumerate(OZ2_EXPECTED_HEADERS)}
    n = sum(1 for r in rows
            if r[I["census_tract_number"]] is not None
            and r[I["rural_status"]] == 1 and r[I["eligible_lic"]] == 0)
    wb.close()
    assert n == OZ2_PUBLISHED_FIGURES["oz2_rural_but_ineligible"]


def test_every_offline_specimen_still_matches_treasurys_file(live_oz2):
    """The offline gates run on real values extracted from this file. If Treasury
    revises a specimen row, the offline suite would silently keep asserting the
    old value — this is the only thing that catches it."""
    for geoid, lic, rural in SPECIMENS:
        assert geoid in live_oz2.index, f"specimen {geoid} has left the file"
        row = live_oz2.loc[geoid]
        assert bool(row["oz2_nomination_eligible"]) is bool(lic), geoid
        want = (bool(rural) if lic else None)
        assert row["oz2_rural_area_qoz"] is want, geoid
    assert live_oz2.loc[REAL_INELIGIBLE_NOINPUT[0], "oz2_inputs_missing"]
    assert not live_oz2.loc[REAL_INELIGIBLE_RURAL[0], "oz2_inputs_missing"]


def test_connecticut_is_keyed_on_the_cog_scheme_and_the_legacy_key_is_absent(live_oz2):
    """The refusal's factual basis, on the live file: Treasury keys CT on
    COG/planning regions, and the legacy key this package's NMTC table uses is
    genuinely absent — the None is correct, not a lookup bug."""
    ct = [g for g in live_oz2.index if g.startswith("09")]
    assert {g[:5] for g in ct} == CT_COG_COUNTY_PREFIXES
    assert REAL_CT_LEGACY_ABSENT not in live_oz2.index
    assert OZ2_TRACT_BINDING.validate_table_scheme(
        live_oz2.index) == TRACT_SCHEME_COG_PLANNING_REGION


def test_the_live_scheme_is_disjoint_from_the_nmtc_tables_in_connecticut(live_oz2):
    """The measurement the whole two-binding design rests on, re-run rather than
    inherited: zero shared Connecticut GEOIDs across the two live tables."""
    from nmtcmapper.data.loader import load_eligibility_table
    nmtc = load_eligibility_table()
    ct_oz2 = {g for g in live_oz2.index if g.startswith("09")}
    ct_nmtc = {g for g in nmtc.index if g.startswith("09")}
    assert len(ct_oz2 & ct_nmtc) == 0
    # ...and identical at the six-digit tract-code level: a pure relabelling.
    assert {g[5:] for g in ct_oz2} == {g[5:] for g in ct_nmtc}


def test_the_decia_coverage_boundary_is_measured_not_assumed(live_oz2):
    """THE PREMISE OF `not-covered-territory`, re-derived from both live files.

    The claim is not "one territory tract came back not-found" — that is an
    anecdote consistent with a typo or a bad vintage. The claim is that the CDFI
    Fund's NMTC LIC table (2016-2020 ACS: 50 states + DC + PR) contains ZERO
    territory tracts while Treasury's OZ 2.0 universe contains 133 of them that
    get real answers. Both halves are asserted here, against the bytes.

    PUERTO RICO IS THE CONTROL. Without it a zero proves nothing about where the
    boundary lies — a table that had dropped every non-state row would also
    return four zeroes. 981 PR rows is what makes this a statement about the
    2016-2020 ACS universe rather than about which FIPS look territorial.

    MUTATION: add "72" to DECIA_TERRITORY_STATE_FIPS -> the PR assertions below
    stay green (they read the tables, not the constant) but the offline gate
    `test_puerto_rico_is_not_treated_as_a_not_covered_territory` reddens.
    """
    from nmtcmapper.data.loader import load_eligibility_table
    from nmtcmapper.data.schema import (
        DECIA_TERRITORY_STATE_FIPS, DECIA_TERRITORY_NAMES,
    )
    f = OZ2_PUBLISHED_FIGURES
    nmtc = load_eligibility_table()
    nmtc_idx = nmtc.index.astype(str)
    oz2_idx = live_oz2.index.astype(str)

    per_jurisdiction = {
        "60": f["oz2_territory_as"], "66": f["oz2_territory_gu"],
        "69": f["oz2_territory_mp"], "78": f["oz2_territory_vi"],
    }
    # The loop must actually run over all four — a shrunk constant would
    # otherwise pass this gate having checked nothing.
    assert DECIA_TERRITORY_STATE_FIPS == set(per_jurisdiction)
    assert set(DECIA_TERRITORY_NAMES) == set(per_jurisdiction)

    total = 0
    for fips, expected in sorted(per_jurisdiction.items()):
        name = DECIA_TERRITORY_NAMES[fips]
        # (a) ZERO rows in the CDFI Fund NMTC table — the coverage boundary.
        assert int(nmtc_idx.str.startswith(fips).sum()) == f["nmtc_territory_tracts"], name
        # (b) a real, non-zero population in Treasury's OZ 2.0 universe.
        n = int(oz2_idx.str.startswith(fips).sum())
        assert n == expected, f"{name}: OZ 2.0 rows moved"
        assert n > 0, name
        total += n
    assert total == f["oz2_territory_tracts"]

    # THE CONTROL: Puerto Rico is covered by the very table the four are absent
    # from, and is deliberately NOT in the territory constant.
    assert int(nmtc_idx.str.startswith("72").sum()) == f["nmtc_pr_tracts"]
    assert f["nmtc_pr_tracts"] > 0
    assert "72" not in DECIA_TERRITORY_STATE_FIPS


def test_live_territory_tracts_get_a_real_oz2_answer_and_no_nmtc_answer(live_oz2):
    """The user-visible consequence, end to end on live data: the OZ 2.0 half
    answers, the NMTC half says NOT COVERED — never "not found", never False.

    This is the half of the finding that must NOT change: territory tracts get
    correct OZ 2.0 verdicts today and this release does not touch that path.
    """
    from nmtcmapper.data.loader import load_eligibility_table
    from nmtcmapper.mapper import NMTCMapper

    m = NMTCMapper.from_sample()
    m._table = load_eligibility_table()
    m._oz2_table = live_oz2

    seen = 0
    for geoid in ("60010950100", "66010950100", "69085950100", "78010970100"):
        if geoid not in live_oz2.index:
            continue          # Treasury re-published; the gate above reports it
        seen += 1
        r = m.check_tract(geoid)
        # NMTC half — not covered, and still INDETERMINATE.
        assert r.eligibility_status == "not-covered-territory", geoid
        assert r.nmtc_eligible is None, geoid
        # OZ 2.0 half — a real answer, untouched by this release.
        assert r.oz2_nomination_status in (
            "eligible-for-nomination", "ineligible-on-treasury-inputs",
            "ineligible-no-inputs-published",
        ), geoid
        assert r.is_oz2_nomination_eligible is not None, geoid
    assert seen == 4, f"only {seen}/4 territory specimens present in the live file"


# ── 0.6.2: the Notice 2026-67 figures quoted by the CHANGELOG correction ─────
# The package does not load either file below (a designation flag and the
# Oct-30 eligibility re-source are 0.7.0 scope). This gate exists only so that
# the figures the 0.6.2 correction PRINTS are derived from Treasury's bytes and
# not typed — the same prose -> manifest -> Treasury seam as the figures above.
# Digests recorded 2026-12-18; a mismatch reports a re-publish.
TREASURY_OCT30_ELIGIBLE = {
    "url": "https://home.treasury.gov/system/files/131/"
           "OZ2-Eligible-Tracts-Data-Transparency-10302026.xlsx",
    "sha256": "04c628ffa3083427ff49c4bb2f559c9de191ea73a2d3d4aacdc8cffbdfa2fa74",
    "sheet": "oz2_for_data_transparency",
}
TREASURY_OCT30_DESIGNATIONS = {
    "url": "https://home.treasury.gov/system/files/131/"
           "OZ2-Designations-2027-Data-Transparency-10302026.xlsx",
    "sha256": "0e385e630433d6a5a39b7750b5ddf4cc9fcd54bcb213cb6ef21effe4f01b6672",
    "sheet": "oz2_designations",
}


def _fetch(spec, tmp_path):
    import requests
    resp = requests.get(spec["url"], timeout=120)
    assert resp.status_code == 200, f"{spec['url']} -> HTTP {resp.status_code}"
    digest = hashlib.sha256(resp.content).hexdigest()
    assert digest == spec["sha256"], (
        f"Treasury re-published {spec['url']}\n  pinned: {spec['sha256']}\n"
        f"  live  : {digest}\nRe-derive OZ2_NOTICE_2026_67_FIGURES before shipping.")
    p = tmp_path / spec["url"].rsplit("/", 1)[1]
    p.write_bytes(resp.content)
    return p


def test_the_notice_2026_67_figures(live_oz2, tmp_path):
    import pandas as pd
    from tests.test_oz2 import OZ2_NOTICE_2026_67_FIGURES as F
    nov = pd.read_excel(_fetch(TREASURY_OCT30_ELIGIBLE, tmp_path),
                        sheet_name=TREASURY_OCT30_ELIGIBLE["sheet"], dtype=str)
    des = pd.read_excel(_fetch(TREASURY_OCT30_DESIGNATIONS, tmp_path),
                        sheet_name=TREASURY_OCT30_DESIGNATIONS["sheet"], dtype=str)
    nov = nov.set_index(nov["census_tract_number"].str.strip().str.zfill(11))
    designated = set(des["Census Tract Number"].str.strip().str.zfill(11))
    march = set(live_oz2.index[live_oz2["oz2_nomination_eligible"]])
    october = set(nov.index[nov["eligible_lic"].astype(int) == 1])
    rural = set(live_oz2.index[live_oz2["oz2_rural_area_qoz"].eq(True)])
    assert rural <= march
    added = october - march
    by_route = nov.loc[sorted(added)]
    special = (by_route["temp_displacement_elig"].astype(int) == 1) | \
              (by_route["post_surv_occ_elig"].astype(int) == 1)
    derived = {
        "designated_2027":          len(designated),
        "designated_on_march_list": len(designated & march),
        "added_after_march":        len(added),
        "added_by_mfi_upper_bound": int((~special).sum()),
        "added_and_designated":     len(added & designated),
        "removed_after_march":      len(march - october),
        "listed_rural_not_designated": len(rural - designated),
    }
    assert derived == F
    # The 128 are the §2.02(4)(b) upper-bound route, measured rather than taken
    # as "the remainder": MFI unreported, ACS upper bound under 70% (the
    # Oct-30 file reports these ratios in PERCENT, unlike the March file).
    ub_rows = by_route[~special]
    assert int(ub_rows["mfi"].isna().sum()) == F["added_by_mfi_upper_bound"]
    assert int((pd.to_numeric(ub_rows["mfi_ub_ratio"]) < 70).sum()) == F["added_by_mfi_upper_bound"]
    # The three named tracts the CHANGELOG and the BUILD evidence use.
    assert "15009031404" in added and nov.loc["15009031404", "temp_displacement_elig"] == "1"
    assert "36081017101" in added and nov.loc["36081017101", "post_surv_occ_elig"] == "1"
    assert "01001020700" in (designated & march)
