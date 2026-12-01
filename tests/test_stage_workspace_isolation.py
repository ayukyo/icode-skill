"""R2 contract: an unreadable ordinary ticket must not freeze the workspace.

A ticket whose own ledger cannot be authenticated is not evidence about the
project's stage history. Discovery records it and keeps scanning; only a ticket
that carries stage evidence (protected metadata markers or a stage_control
event) may fail the whole scan closed. See
docs/stage-discovery-workspace-blocker-2026-12-01.md.
"""
import contextlib
import io
import json
from pathlib import Path
import unittest
from unittest import mock

import test_candidate_storage_control as fixtures


class WorkspaceIsolationTests(fixtures.StorageControlTests):
    def damage_side_definition(self):
        """Create a typed ledger with a side-store definition, then corrupt it."""
        self.update()
        side = sorted((self.directory / ".ico_storage" / "definitions").rglob("*.json"))
        self.assertTrue(side, "fixture must produce content-addressed definitions")
        side[0].write_bytes(side[0].read_bytes() + b" ")
        return side[0]

    def mark_stage_binding(self):
        path = self.directory / self.api.METADATA_NAME
        physical = json.loads(path.read_text(encoding="utf-8"))
        physical["value"].setdefault("extensions", {})["stage_binding"] = {
            "version": 1, "stage_id": "one"}
        path.write_text(json.dumps(physical), encoding="utf-8")

    def run_cli(self, *argv):
        args = self.api.build_parser().parse_args(argv)
        with contextlib.redirect_stdout(io.StringIO()) as stream:
            code = args.func(args)
        return code, json.loads(stream.getvalue())

    def test_create_succeeds_with_warning_when_sibling_ticket_is_unreadable(self):
        self.damage_side_definition()
        next_dir = self.directory.parent / ".icode_output_2"
        code, payload = self.run_cli(
            "create", "--dir", str(next_dir), "--ticket-id", "workspace-isolation",
            "--requirement", "ordinary next task", "--birth", "plan")
        self.assertEqual(code, 0)
        self.assertTrue(payload["ok"])
        self.assertTrue((next_dir / self.api.METADATA_NAME).is_file())
        warnings = payload["warnings"]
        self.assertEqual(len(warnings), 1)
        self.assertEqual(warnings[0]["control_root"], str(self.directory))
        self.assertEqual(warnings[0]["reason"], "definition_tampered")
        self.assertEqual(warnings[0]["action"], "quarantine")

    def test_unsupported_side_store_warns_with_upgrade_action(self):
        """Field shape: the reader cannot resolve a definition that is on disk."""
        self.update()
        side = sorted((self.directory / ".ico_storage" / "definitions").rglob("*.json"))[0]
        # stage_module() rebuilds its namespace from this module's globals, so
        # patch the control module rather than the cached namespace.
        failure = self.api.ControlError(
            "candidate storage ledger: missing or forward manifest reference: " + side.stem)
        real_decode = self.api.decode_control_ledger

        def fail_on_existing(records, **kwargs):
            if records and Path(kwargs.get("out_dir") or "") == self.directory:
                raise failure
            return real_decode(records, **kwargs)

        next_dir = self.directory.parent / ".icode_output_2"
        with mock.patch.object(self.api, "decode_control_ledger", side_effect=fail_on_existing):
            code, payload = self.run_cli(
                "create", "--dir", str(next_dir), "--ticket-id", "upgrade-required",
                "--requirement", "ordinary next task", "--birth", "plan")
        self.assertEqual(code, 0)
        warning = payload["warnings"][0]
        self.assertEqual(warning["reason"], "definition_store_unsupported")
        self.assertEqual(warning["action"], "upgrade_control_plane")
        self.assertIn("升级控制面", warning["hint"])

    def test_create_next_surfaces_the_same_warning(self):
        self.damage_side_definition()
        index_path = Path(self.tmp.name) / "index.json"
        code, payload = self.run_cli(
            "create-next", "--workspace", str(Path(self.tmp.name).resolve()),
            "--requirement", "ui next task", "--request-id", "ui-request",
            "--index", str(index_path))
        self.assertEqual(code, 0)
        self.assertTrue(payload["ok"])
        self.assertEqual(len(payload["warnings"]), 1)
        self.assertEqual(payload["warnings"][0]["reason"], "definition_tampered")

    def test_create_fails_closed_when_unreadable_ticket_has_stage_marker(self):
        self.damage_side_definition()
        self.mark_stage_binding()
        next_dir = self.directory.parent / ".icode_output_2"
        args = self.api.build_parser().parse_args(
            ["create", "--dir", str(next_dir), "--ticket-id", "blocked",
             "--requirement", "must not be created", "--birth", "plan"])
        with self.assertRaises(self.api.ControlError) as error:
            with contextlib.redirect_stdout(io.StringIO()):
                args.func(args)
        diagnostic = error.exception.extra["discovery"]
        self.assertEqual(diagnostic["reason"], "definition_tampered")
        self.assertEqual(error.exception.extra["recovery"]["action"], "quarantine")
        self.assertFalse(next_dir.exists())

    def test_classify_distinguishes_upgrade_missing_and_tampered(self):
        self.update()
        side = sorted((self.directory / ".ico_storage" / "definitions").rglob("*.json"))[0]
        sha = side.stem
        present = self.api.ControlError(
            "candidate storage ledger: missing or forward manifest reference: " + sha)
        failure = self.api.classify_control_failure(self.directory, present, [])
        self.assertEqual(failure["cause"], "definition_store_unsupported")
        self.assertEqual(failure["action"], "upgrade_control_plane")

        missing = self.api.ControlError(
            "candidate storage ledger: missing or forward manifest reference: " + "f" * 64)
        failure = self.api.classify_control_failure(self.directory, missing, [])
        self.assertEqual(failure["cause"], "definition_missing")
        self.assertEqual(failure["action"], "repair")

        side.write_bytes(side.read_bytes() + b" ")
        tampered = self.api.ControlError(
            "candidate storage ledger: corrupt manifest definition side file")
        failure = self.api.classify_control_failure(self.directory, tampered, [])
        self.assertEqual(failure["cause"], "definition_tampered")
        self.assertEqual(failure["action"], "quarantine")

    def test_unproven_matches_suffixed_ledger_damage(self):
        stage = self.api.stage_module()
        suffixed = self.api.ControlError(
            "stage: stage discovery control ledger hash/schema/identity is damaged; "
            "candidate storage: candidate storage ledger: missing or forward manifest reference: "
            + "f" * 64)
        self.assertTrue(stage._unproven(suffixed))
        self.assertTrue(stage._unproven(self.api.ControlError(
            "stage: stage discovery control ledger has no authenticated origin")))
        self.assertFalse(stage._unproven(self.api.ControlError(
            "stage: stage history discovery byte budget exhausted")))

    def test_repair_is_read_only_and_classifies_tampered_definition(self):
        self.update()
        before = {path: path.read_bytes() for path in self.directory.rglob("*") if path.is_file()}
        code, payload = self.run_cli("repair", "--dir", str(self.directory))
        self.assertEqual(code, 0)
        self.assertTrue(payload["read_only"])
        self.assertEqual(payload["verdict"], "ok")
        self.assertEqual(payload["ticket_id"], "storage-fixture")

        side = sorted((self.directory / ".ico_storage" / "definitions").rglob("*.json"))[0]
        side.write_bytes(side.read_bytes() + b" ")
        before = {path: path.read_bytes() for path in self.directory.rglob("*") if path.is_file()}
        code, payload = self.run_cli("repair", "--dir", str(self.directory))
        self.assertEqual(code, 1)
        self.assertEqual(payload["verdict"], "definition_tampered")
        self.assertEqual(payload["action"], "quarantine")
        self.assertTrue(payload["side_store"]["corrupt"] >= 1)
        self.assertEqual(before, {path: path.read_bytes() for path in self.directory.rglob("*") if path.is_file()})

    def test_quarantine_dry_run_apply_and_idempotent(self):
        self.update()
        index_path = Path(self.tmp.name) / "index.json"
        args = self.api.build_parser().parse_args(
            ["index-write", "--ticket-dir", str(self.directory), "--index", str(index_path)])
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(args.func(args), 0)
        entry = json.loads(index_path.read_text(encoding="utf-8"))["tickets"][0]
        self.assertFalse(entry["stale"])

        code, payload = self.run_cli(
            "quarantine", "--dir", str(self.directory), "--index", str(index_path))
        self.assertEqual(code, 0)
        self.assertFalse(payload["applied"])
        self.assertTrue(self.directory.is_dir())

        code, payload = self.run_cli(
            "quarantine", "--dir", str(self.directory), "--index", str(index_path), "--apply")
        self.assertEqual(code, 0)
        self.assertTrue(payload["applied"])
        destination = self.directory.parent / ".quarantine" / self.directory.name
        self.assertFalse(self.directory.exists())
        self.assertTrue((destination / self.api.METADATA_NAME).is_file())
        entry = json.loads(index_path.read_text(encoding="utf-8"))["tickets"][0]
        self.assertTrue(entry["stale"])
        self.assertEqual(entry["stale_reason"], "quarantined")

        code, payload = self.run_cli(
            "quarantine", "--dir", str(self.directory), "--index", str(index_path), "--apply")
        self.assertEqual(code, 0)
        self.assertTrue(payload["already_quarantined"])
        self.assertFalse(self.directory.exists())

        # The stale entry still owns .icode_output_1; the next UI birth must not
        # reuse that number or its index-write would fail with out_dir_ownership.
        workspace = Path(self.tmp.name).resolve()
        code, payload = self.run_cli(
            "create-next", "--workspace", str(workspace), "--requirement",
            "after quarantine", "--request-id", "after-quarantine", "--index", str(index_path))
        self.assertEqual(code, 0)
        self.assertTrue(payload["out_dir"].endswith(".icode_output_2"), payload["out_dir"])


if __name__ == "__main__":
    unittest.main()