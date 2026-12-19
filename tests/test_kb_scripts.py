"""Script dòng lệnh của kho kiến thức: kb_template, kb_import, kb_publish."""

from scripts import kb_import, kb_publish, kb_template
from tests.kb_workbook import sample_rows, write_workbook


def publish_args(*argv: str):
    return kb_publish.build_parser().parse_args(list(argv))


def test_kb_template_tao_file_mau(tmp_path, capsys):
    out = tmp_path / "mau.xlsx"
    kb_template.main([str(out)])
    assert out.exists()
    assert str(out) in capsys.readouterr().out


async def test_kb_import_in_ban_moi_va_buoc_tiep_theo(db_maker, tmp_path, capsys):
    path = write_workbook(tmp_path / "kb.xlsx", sample_rows())
    assert await kb_import.run(path, by="Trung", dry_run=False) == 0
    out = capsys.readouterr().out
    assert "symptom headache bản 1" in out
    assert "kb_publish approve" in out

    assert await kb_import.run(path, by="Trung", dry_run=False) == 0
    assert "Không có bản mới" in capsys.readouterr().out


async def test_kb_import_dry_run_noi_ro_chua_ghi(db_maker, tmp_path, capsys):
    path = write_workbook(tmp_path / "kb.xlsx", sample_rows())
    assert await kb_import.run(path, by="Trung", dry_run=True) == 0
    assert "DRY RUN" in capsys.readouterr().out
    assert await kb_publish.run(publish_args("status")) == 0
    assert "headache" not in capsys.readouterr().out


async def test_kb_import_co_loi_tra_ma_1_va_in_tung_loi(db_maker, tmp_path, capsys):
    rows = sample_rows()
    rows["symptom_links"][1] = rows["symptom_links"][1][:5] + ("emergency",)
    path = write_workbook(tmp_path / "kb.xlsx", rows)
    assert await kb_import.run(path, by="Trung", dry_run=False) == 1
    out = capsys.readouterr().out
    assert "chưa ghi gì vào DB" in out
    assert "symptom_links!3" in out


async def test_kb_publish_duyet_xem_va_bao_loi(db_maker, tmp_path, capsys):
    await kb_import.run(write_workbook(tmp_path / "kb.xlsx", sample_rows()), by="Trung", dry_run=False)
    capsys.readouterr()

    # Triệu chứng trước red flag: bị từ chối, in lỗi.
    assert await kb_publish.run(publish_args(
        "approve", "symptom", "headache", "--version", "1", "--reviewer", "BS. Bình",
    )) == 1
    assert "unknown_red_flag" in capsys.readouterr().out

    for key in ("rf_thunderclap_headache", "rf_child_lethargy"):
        assert await kb_publish.run(publish_args(
            "approve", "red_flag", key, "--version", "1", "--reviewer", "BS. Bình",
        )) == 0
    assert await kb_publish.run(publish_args(
        "approve", "symptom", "headache", "--version", "1", "--reviewer", "BS. Bình",
    )) == 0
    capsys.readouterr()

    assert await kb_publish.run(publish_args("status")) == 0
    assert "headache" in capsys.readouterr().out

    assert await kb_publish.run(publish_args("show", "symptom", "headache")) == 0
    assert "Nghỉ ngơi ở nơi yên tĩnh" in capsys.readouterr().out

    assert await kb_publish.run(publish_args(
        "reject", "symptom", "headache", "--version", "1", "--reviewer", "BS. Bình", "--note", "x",
    )) == 1
    assert "draft" in capsys.readouterr().out

    assert await kb_publish.run(publish_args("retire", "symptom", "headache", "--actor", "BS. Bình")) == 0
    assert await kb_publish.run(publish_args(
        "rollback", "symptom", "headache", "--version", "1", "--actor", "BS. Bình",
    )) == 0
