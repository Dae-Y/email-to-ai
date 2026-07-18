import argparse
from pathlib import Path

from email_to_ai.pipeline import process_directory


def build_arg_parser():
    parser = argparse.ArgumentParser(
        prog="email-to-ai",
        description="Convert .msg and .eml email archives into AI-ready Markdown.",
    )

    parser.add_argument(
        "input_dir",
        nargs="?",
        default="input",
        help="Directory containing .msg and .eml files. Default: input",
    )

    parser.add_argument(
        "output_dir",
        nargs="?",
        default="output",
        help="Directory where converted files will be written. Default: output",
    )

    parser.add_argument(
        "--clear",
        action="store_true",
        help="Clear output directory before processing, except .gitkeep.",
    )

    return parser


def main():
    parser = build_arg_parser()
    args = parser.parse_args()

    summary = process_directory(
        input_dir=Path(args.input_dir),
        output_dir=Path(args.output_dir),
        clear_output=args.clear,
    )

    print("")
    print("email-to-ai MVP 0.2 complete")
    print("--------------------------------")
    print(f"Input directory : {summary['input_dir']}")
    print(f"Output directory: {summary['output_dir']}")
    print(f"Files found     : {summary['files_found']}")
    print(f"Emails parsed   : {summary['emails_parsed']}")
    print(f"Attachments     : {summary['attachments']}")
    print(f"Errors          : {summary['errors']}")
    print(f"ZIP output      : {summary['zip_path']}")
    print("")
    out_dir = summary['output_dir']
    print("Main outputs:")
    print(f"- {out_dir}/all_emails.md")
    print(f"- {out_dir}/manifest.csv")
    print(f"- {out_dir}/attachment_manifest.csv")
    print(f"- {out_dir}/asset_report.md")
    print(f"- {out_dir}/sender_profiles.md")
    print(f"- {out_dir}/archive_index.md")
    print(f"- {out_dir}/AI_UPLOAD_GUIDE.md")
    print(f"- {out_dir}/ai_chunks/")
    print(f"- {out_dir}/raw_emails/")
    print(f"- {out_dir}/attachments/")
    print(f"- {out_dir}/inline_assets/")
    print(f"- {out_dir}/boilerplate_assets/")
    print(f"- {out_dir}/email-to-ai-output.zip")
    print("")


if __name__ == "__main__":
    main()
