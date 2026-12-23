import argparse
import json
import sys

def count_text(text):
    """
    Count lines, words, and characters in a given text string.
    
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
    
    Returns:
        dict: A dictionary with keys 'lines', 'words', 'chars' and their counts.
    """
    try:
        with open(filepath, 'r', encoding='utf-8') as f:
            text = f.read()
        return count_text(text)
    except FileNotFoundError:
        raise FileNotFoundError(f"File not found: {filepath}")
    except OSError as e:
        raise OSError(f"Error reading file {filepath}: {e}")

def main(argv=None):
    parser = argparse.ArgumentParser(description="Count lines, words, and characters in a text file.")
    parser.add_argument('filepath', nargs='?', help="Path to the input file. If omitted, reads from stdin.")
    parser.add_argument('--json', action='store_true', help="Output result in JSON format.")
    
    args = parser.parse_args(argv)
    
    try:
        if args.filepath:
            result = count_file(args.filepath)
        else:
            text = sys.stdin.read()
            result = count_text(text)
        
        if args.json:
            print(json.dumps(result))
        else:
            print(f"{result['lines']} {result['words']} {result['chars']}")
            
        return 0
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1

if __name__ == '__main__':
    sys.exit(main())