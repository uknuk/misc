#!/usr/bin/python3

from os import path, environ
from PyPDF2 import PdfReader, PdfWriter
from PyPDF2.generic import NameObject, ArrayObject, NumberObject
from PyPDF2.generic._fit import Fit
import sys
import argparse
import re
import roman
import pdfplumber
from collections import Counter

ROOT = path.join(environ['HOME'], 'docs')

TOC_PATTERNS = {
    'dots': r'^(\s*)(.+?)\s*[.\s]{2,}(\d+)\s*$',  # Title ........ 15
    'spaces': r'^(\s*)(.+?)\s{2,}(\d+)\s*$',      # Title        15
    'tabs': r'^(\s*)(.+?)\t+(\d+)\s*$',           # Title	15
    'numbered': r'^(\s*)(\d+\.?\d*\s+.+?)\s*[.\s]{2,}(\d+)\s*$',  # 1.1 Title ... 15
    'mixed': r'^(\s*)(.+?)\s*[.\s\t]{2,}(\d+)\s*$',  # Flexible (dots/spaces/tabs)
    'numbered_space': r'^(\s*)(\d+\.\s+.+?)\s+(\d+)\s*$',  # 1. title 15
}


PAGE_PATTERNS = {
    'loose': r'(?i)(table\s+of\s+)?contents|index',  # Matches anywhere
    'strict': r'(?im)^\s*(contents|index|table\s+of\s+contents)\s*$',  # Own line only
}


def print_exc(line):
    exc_type, exc_value, exc_traceback = sys.exc_info()
    print(exc_type.__name__, ':', exc_value)
    print('line: ', line)


def parse(line, args):
    *head, tail = line.split()
    try:
        page = int(tail) + args.offset
    except ValueError:
        try:
            tail = tail.rstrip()
            if tail.isupper():
                print(f"Skipping {line} because of non-numerical {tail}")
                page = None
            else:
                page = roman.fromRoman(tail.upper()) + args.roman_offset
        except:
            print(f"Skipping {line} because of non-numerical {tail}")
            page = None

    return head, page


def detect_toc_pattern(pdf_path, page_pattern, max_pages=50):
    """Auto-detect which TOC pattern matches best.
    
    :param pdf_path: Path to the PDF file
    :param page_pattern: Regex pattern to identify TOC pages
    :param max_pages: Maximum pages to scan
    :returns: Name of best matching pattern
    """
    pattern_scores = {name: 0 for name in TOC_PATTERNS.keys()}
    
    with pdfplumber.open(pdf_path) as pdf:
        in_toc = False
        
        for page_num, page in enumerate(pdf.pages[:max_pages]):
            try:
                text = page.extract_text(layout=False)
            except Exception:
                continue
                
            if not text:
                continue
            
            # Check if this page contains TOC
            if not in_toc:
                if re.search(page_pattern, text):
                    in_toc = True
            
            if not in_toc:
                continue
            
            lines = text.split('\n')
            
            # Try each pattern and count matches
            for pattern_name, pattern_regex in TOC_PATTERNS.items():
                for line in lines:
                    if re.match(pattern_regex, line.strip()):
                        pattern_scores[pattern_name] += 1
            
            # Stop after finding some matches
            if sum(pattern_scores.values()) > 20:
                break
    
    # Return pattern with highest score
    best_pattern = max(pattern_scores.items(), key=lambda x: x[1])
    print(f"Pattern scores: {pattern_scores}")
    
    if best_pattern[1] == 0:
        print("No patterns matched, defaulting to 'dots'")
        return 'dots'
    
    return best_pattern[0]

def split_seq(lines):
    numbers = [l for l in lines if re.fullmatch(r'\d+', l.strip())]
    texts = [l for l in lines if l.strip() and not re.fullmatch(r'\d+', l.strip())]
    return numbers, texts


def is_seq(numbers, texts):
    return len(numbers) > 0 and abs(len(numbers) - len(texts)) <= 2


def detect_offset(pdf_path, lines, max_offset=60, samples=10):
    """Find (physical page - printed page) by locating entry titles at the top of later pages."""
    numbers, texts = split_seq(lines)
    if is_seq(numbers, texts):
        pairs = [(t.strip(), int(n)) for t, n in zip(texts, numbers)]
    else:
        pairs = []
        for line in lines:
            *head, tail = line.split() or ['', '']
            if tail.isdigit():
                pairs.append((' '.join(w for w in head if w != '.'), int(tail)))
    pairs = [(t, p) for t, p in pairs if len(t) >= 4 and p > 0][:samples]

    def norm(s):
        return re.sub(r'\W+', ' ', s.lower()).strip()

    votes = Counter()
    heads = {}
    with pdfplumber.open(pdf_path) as pdf:
        def head(index):
            if index not in heads:
                page_lines = (pdf.pages[index].extract_text() or '').split('\n')
                toc_like = sum(bool(re.match(TOC_PATTERNS['mixed'], l.strip())) for l in page_lines)
                # Contents pages repeat every title, so they must not count as the chapter page.
                heads[index] = None if toc_like > len(page_lines) / 2 else norm(' '.join(page_lines[:5]))
            return heads[index]

        for title, printed in pairs:
            candidates = [norm(title)]
            bare = norm(re.sub(r'^\S*\d\S*\s+', '', title))
            if len(bare) >= 4:
                candidates.append(bare)
            for phys in range(printed, min(printed + max_offset, len(pdf.pages)) + 1):
                text = head(phys - 1)
                if text and any(c in text for c in candidates):
                    votes[phys - printed] += 1
                    break

    if not votes or votes.most_common(1)[0][1] < 2:
        sys.exit('Could not detect the page offset, pass it explicitly')
    offset, count = votes.most_common(1)[0]
    print(f"Detected offset {offset} ({count} of {len(pairs)} entries agree)")
    return offset


def add(writer, lines, args):
    """Universal smart hierarchical bookmarks - auto-detects format and handles all cases"""
    
    # Auto-detect seq format (separate lines for titles and pages)
    # Check if we have alternating text/number lines or separate title/page sections
    numbers_only, text_only = split_seq(lines)
    
    # If we have roughly equal numbers of pure-number lines and text lines, it's seq format
    if is_seq(numbers_only, text_only):
        print(f"Detected seq format: {len(text_only)} titles, {len(numbers_only)} pages")
        # Process as seq format
        for num, title in enumerate(text_only):
            if num < len(numbers_only):
                page = int(numbers_only[num]) + args.offset
                print(f"{title} -> {page}")
                writer.add_outline_item(title, page - 1, fit=Fit.fit_horizontally())
        return
    
    # Standard format processing
    print("Detected standard format (title + page on same line)")
    marks = {}
    last_parent = None
    
    for line in lines:
        try:
            head, page = parse(line, args)
            if not page:
                continue

            if not head:
                continue
                
            index = head[0]
            parent_ref = None
            
            # Case 1: ANNEX or other special top-level markers
            if index.upper() in ['ANNEX', 'APPENDIX', 'CHAPTER']:
                title = ' '.join(head)
                bookmark_ref = writer.add_outline_item(title, page - 1, fit=Fit.fit_horizontally())
                marks[index] = bookmark_ref
                last_parent = bookmark_ref
                continue
            
            # Case 2: Multi-level numbered entries (1, 1.1, 1.1.1, etc.)
            if re.match(r'^\d+(\.\d+)*$', index):
                parts = index.split('.')
                
                # Find parent based on hierarchy level
                if len(parts) > 1:
                    parent_key = '.'.join(parts[:-1])
                    parent_ref = marks.get(parent_key)
                
                # Remove dots from head if present
                head = [item for item in head if item != '.']
                title = ' '.join(head)
                bookmark_ref = writer.add_outline_item(title, page - 1, parent_ref, fit=Fit.fit_horizontally())
                marks[index] = bookmark_ref
                
                # Track last parent for auto-style entries
                if len(parts) == 1:
                    last_parent = bookmark_ref
                continue
            
            # Case 3: Auto-style (detect dots in middle of head indicating sub-entry)
            if '.' in head:
                # This is a sub-entry under the last parent
                head = [item for item in head if item != '.']
                title = ' '.join(head)
                writer.add_outline_item(title, page - 1, last_parent, fit=Fit.fit_horizontally())
            else:
                # Case 4: Flat entry (no hierarchy detected)
                title = ' '.join(head)
                bookmark_ref = writer.add_outline_item(title, page - 1, fit=Fit.fit_horizontally())
                last_parent = bookmark_ref
                
        except (IndexError, ValueError, KeyError) as e:
            print_exc(line)
            continue


def extract_toc(pdf_path, pattern_name='auto', page_pattern_name='loose', max_pages=50):
    """Extract table of contents from PDF text using pdfplumber.
    
    :param pdf_path: Path to the PDF file
    :param pattern_name: Name of TOC pattern to use (dots, spaces, tabs, numbered, mixed, auto)
    :param page_pattern_name: Name of page pattern to identify TOC pages
    :param max_pages: Maximum pages to scan for TOC
    :returns: List of tuples (title, page_number, indent_level)
    """
    print(f"Using TOC pattern: {pattern_name}")
    print(f"Using page pattern: {page_pattern_name}")
    
    page_pattern = PAGE_PATTERNS.get(page_pattern_name, PAGE_PATTERNS['loose'])
    print(f"Page regex: {page_pattern}")
    
    # Auto-detect pattern if requested
    if pattern_name == 'auto':
        print("Auto-detecting TOC pattern...")
        pattern_name = detect_toc_pattern(pdf_path, page_pattern, max_pages)
        print(f"✓ Detected pattern: {pattern_name}")
    
    toc_pattern = TOC_PATTERNS.get(pattern_name, TOC_PATTERNS['dots'])
    
    toc_entries = []
    in_toc = False
    
    with pdfplumber.open(pdf_path) as pdf:
        for page_num, page in enumerate(pdf.pages[:max_pages]):
            try:
                text = page.extract_text(layout=False)
            except Exception as e:
                print(f"Warning: Could not extract text from page {page_num + 1}: {e}")
                continue
                
            if not text:
                continue

            print(f"\n=== Page {page_num + 1} ===")
            # Show first few lines for debugging
            lines = text.split('\n')
            print(f"First 5 lines:")
            for line in lines[:5]:
                print(f"  '{line}'")
            
            # Check if this page contains TOC
            if not in_toc:
                if re.search(page_pattern, text):
                    in_toc = True
                    print(f"✓ Found TOC starting at page {page_num + 1}")
                else:
                    print(f"✗ No TOC match on this page")
            
            if not in_toc:
                continue
            
            valid_entries_on_page = 0
            
            # Process lines with look-ahead for split entries
            i = 0
            while i < len(lines):
                line = lines[i].strip()
                
                # Check if current line matches TOC pattern
                match = re.match(toc_pattern, line)
                if match:
                    indent = len(match.group(1))
                    title = match.group(2).strip()
                    page_ref = int(match.group(3))
                    level = indent // 2
                    
                    toc_entries.append((title, page_ref, level))
                    valid_entries_on_page += 1
                    print(f"  ✓ Matched: {title} -> {page_ref}")
                    i += 1
                    continue
                
                # Check if line looks like a title without page (ends with dots or no number)
                # and next line has the page number
                if i + 1 < len(lines):
                    next_line = lines[i + 1].strip()
                    # Try to match: title line + continuation line with page number
                    partial_match = re.match(r'^(\s*)(\d+\.?\d*\s*.+?)[\s.]*$', line)
                    page_match = re.match(r'^[\s.]+(\d+)\s*$', next_line)
                    
                    if partial_match and page_match:
                        indent = len(partial_match.group(1))
                        title = partial_match.group(2).strip()
                        page_ref = int(page_match.group(1))
                        level = indent // 2
                        
                        toc_entries.append((title, page_ref, level))
                        valid_entries_on_page += 1
                        print(f"  ✓ Matched (split): {title} -> {page_ref}")
                        i += 2  # Skip both lines
                        continue
                
                i += 1

            # Stop if we're in TOC but found no entries
            if in_toc and valid_entries_on_page == 0 and len(toc_entries) > 5:
                print(f"TOC ends at page {page_num + 1}")
                break
    
    return toc_entries


def save_toc(pdf_path, output_txt_path, pattern_name, page_pattern_name):
    """Extract TOC from PDF and save to text file.
    
    :param pdf_path: Path to the PDF file
    :param output_txt_path: Path where to save the text file
    :param pattern_name: Name of TOC pattern to use
    :param page_pattern_name: Name of page pattern to identify TOC pages
    """
    toc = extract_toc(pdf_path, pattern_name, page_pattern_name)
    
    with open(output_txt_path, 'w', encoding='utf-8') as f:
        for title, page_num, level in toc:
            indent = '  ' * level
            f.write(f"{indent}{title} {page_num}\n")
    
    print(f"TOC extracted to {output_txt_path} ({len(toc)} entries)")


def main(args):
    if args.action == 'extract':
        pdf_path = path.join(ROOT, "in", args.input + '.pdf')
        txt_path = path.join(ROOT, "in", args.input + '.txt')
        save_toc(pdf_path, txt_path, args.toc_pattern, args.page_pattern)
        return
    
    pdf_file = args.input + '.pdf'
    txt_path = path.join(ROOT, "in", args.input + '.txt')
    if not path.exists(txt_path):
        save_toc(path.join(ROOT, "in", pdf_file), txt_path, args.toc_pattern, args.page_pattern)

    with open(txt_path) as f:
        lines = [l.rstrip() for l in f.readlines()]

    if args.offset is None:
        args.offset = detect_offset(path.join(ROOT, "in", pdf_file), lines)

    writer = PdfWriter()
    
    # Load original PDF and add all pages
    with open(path.join(ROOT, "in", pdf_file), 'rb') as f:
        reader = PdfReader(f)
        for page in reader.pages:
            writer.add_page(page)
    
    add(writer, lines, args)
    
    # Set viewer preferences for FitWidth on document open
    writer._root_object.update({
        NameObject('/OpenAction'): ArrayObject([
            writer.pages[0].indirect_reference,
            NameObject('/FitH'),
            NumberObject(0)
        ]),
        NameObject('/PageMode'): NameObject('/UseOutlines'),
        NameObject('/PageLayout'): NameObject('/SinglePage')
    })
    
    # Write output PDF
    with open(path.join(ROOT, "out", args.input + '_b.pdf'), 'wb') as outStream:
        writer.write(outStream)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('input')
    parser.add_argument('action', choices=['extract', 'add'])
    parser.add_argument('offset', type=int, nargs='?', default=None,
                        help='physical page minus printed page (default: detect automatically)')
    parser.add_argument('-r', '--roman_offset', type=int, default=0)
    parser.add_argument('--toc-pattern', type=str, default='auto',
                        choices=['auto'] + list(TOC_PATTERNS.keys()),
                        help='TOC pattern type: auto (detect), dots, spaces, tabs, numbered, numbered_space, or mixed')
    parser.add_argument('--page-pattern', type=str, default='loose',
                        choices=list(PAGE_PATTERNS.keys()),
                        help='Page pattern to identify TOC pages: default, contents, toc, or index')

    args = parser.parse_args()
    
    main(args)
