from pathlib import Path
import json
import subprocess
import sys
from email_to_ai.application import run_conversion_to_new_directory
from email_to_ai.progress import ProgressEvent

def test_progress_callback(tmp_path: Path):
    input_dir = tmp_path / "input"
    input_dir.mkdir()
    
    # Create one valid .eml and one invalid .msg (to trigger a parsing failure)
    (input_dir / "email1.eml").write_text("From: a\nSubject: test\n\nhello", encoding="utf-8")
    (input_dir / "email2.msg").write_bytes(b"invalid_msg_content")
    
    output_parent = tmp_path / "output_parent"
    output_parent.mkdir()
    
    events = []
    def callback(event: ProgressEvent):
        events.append(event)
        
    result = run_conversion_to_new_directory(
        input_dir=input_dir,
        output_parent_dir=output_parent,
        progress=callback,
    )
    
    # Assertions
    assert len(events) >= 5
    
    # First event should be discovering
    assert events[0].stage == "discovering"
    
    # There should be parsing events
    parsing_events = [e for e in events if e.stage == "parsing"]
    assert len(parsing_events) >= 3 # Preparing to parse (0 of 2), email 1, email 2
    
    # Start parsing event
    assert parsing_events[0].current == 0
    assert parsing_events[0].total == 2
    
    # Last parsing event should reach total even with the invalid .msg failing
    assert parsing_events[-1].current == 2
    assert parsing_events[-1].total == 2
    
    # Check exporting and packaging stages are emitted
    stages = [e.stage for e in events]
    assert "exporting" in stages
    assert "packaging" in stages
    
    # complete is the final stage
    assert events[-1].stage == "complete"
    assert events[-1].current == 2
    assert events[-1].total == 2
    
    # Check that no callback preserves existing behavior
    result_no_cb = run_conversion_to_new_directory(
        input_dir=input_dir,
        output_parent_dir=output_parent,
        progress=None,
    )
    assert result_no_cb.success is True

def test_jsonl_bridge_progress(tmp_path: Path):
    input_dir = tmp_path / "input"
    input_dir.mkdir()
    (input_dir / "email1.eml").write_text("From: a\nSubject: test\n\nhello", encoding="utf-8")
    (input_dir / "email2.eml").write_text("From: b\nSubject: test2\n\nworld", encoding="utf-8")
    
    output_parent = tmp_path / "output_parent"
    output_parent.mkdir()
    
    # Run the bridge as a subprocess with --progress-jsonl
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "email_to_ai.desktop_bridge",
            "convert",
            "--input",
            str(input_dir),
            "--output-parent",
            str(output_parent),
            "--progress-jsonl",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="strict",
    )
    
    assert proc.returncode == 0
    
    lines = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]
    assert len(lines) >= 3
    
    # Parse each line as JSON
    parsed_lines = [json.loads(line) for line in lines]
    
    # Check that all lines contain valid protocol fields
    for pl in parsed_lines:
        assert pl["protocol_version"] == 1
        assert pl["ok"] is True
        
    # Check progress lines format
    progress_lines = [pl for pl in parsed_lines if pl["event"] == "conversion_progress"]
    assert len(progress_lines) > 0
    for pl in progress_lines:
        assert "stage" in pl["data"]
        assert "message" in pl["data"]
        
    # Check that final result is the last protocol result
    final_result = parsed_lines[-1]
    assert final_result["event"] == "conversion_result"
    assert final_result["data"]["emails_parsed"] == 2
