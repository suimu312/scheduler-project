import argparse
import json
import sys

def count_text(text):
    """
    Count lines, words, and characters in a given text string.

    Args:
        text (str): Input text to analyze.

    Returns:
        dict: A dictionary with keys 'lines', 'words', 'chars' and their counts.
    """
    lines = text.count('\n') + (1 if text and not text.endswith('\n') else 0)
    words = len(text.split())
    chars = len(text)
    return {'lines': lines, 'words': words, 'chars': chars}

def count_file(filepath):
    """
    Count lines, words, and characters in a file.

    Args:
        filepath (str): Path to the input file.

    Returns:
        dict: A dictionary with keys 'lines', 'words', 'chars' and their counts.

    Raises:
        FileNotFoundError: If the file does not exist.
        OSError: For other I/O errors.
    """
    with open(filepath, 'r', encoding='utf-8') as f:
        content = f.read()
    return count_text(content)

def main(argv=None):
    parser = argparse.ArgumentParser(description='Count lines, words, and characters in a text file.')
    parser.add_argument('file', help='Path to the input text file.')
    parser.add_argument('--json', action='store_true', help='Output result in JSON format.')

    args = parser.parse_args(argv)

    try:
        result = count_file(args.file)
        if args.json:
            print(json.dumps(result))
        else:
            print(f"lines {result['lines']} words {result['words']} chars {result['chars']}")
        return 0
    except FileNotFoundError:
        print(f"Error: File '{args.file}' not found.", file=sys.stderr)
        return 1
    except OSError as e:
        print(f"Error reading file '{args.file}': {e}", file=sys.stderr)
        return 1
    except Exception as e:
        print(f"Unexpected error: {e}", file=sys.stderr)
        return 1

if __name__ == '__main__':
    sys.exit(main())