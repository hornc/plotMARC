#!/usr/bin/env python3
import argparse
import csv
import numpy as np
import re

from collections import Counter
from datetime import datetime
from pathlib import Path
from pymarc import MARCReader
from matplotlib import pyplot as plt
from matplotlib.ticker import StrMethodFormatter
from matplotlib_venn import venn3


ABOUT = """
Script to analyse one or more MARC21 collections
for identifier representation, and dates covered.

By default looks for *.mrc files in the current directory.

"""


BINSIZE = 10
LIMIT = 1000
RE_DATE = re.compile(r'[12][0-9]{3}')
BIN_NORMAL = 1700
BIN_EARLY = 1400  # no date / suspicious date bin
DATE_LABELS = ['N/F', '<1700']  # N/F = No valid date found
I_LABEL = 'Bibliographic Identifiers'
D_LABEL = 'Publication Dates'
ID_CATS = ['Other / No IDs', 'ISBN only', 'LCCN only', 'ISBN & LCCN', 'OCN only', 'ISBN & OCN', 'LCCN & OCN', 'All 3 IDs']
ID_CATS_ABBR = ['No_IDs', 'ISBN', 'LCCN', 'IS+LC', 'OCN', 'IS+OC', 'LC+OC', 'All_3_IDs']
RE_OCLC = re.compile(r'.*(\(OCoLC|OCoOC|ocm|ocn)')


def output_tsv(name, venn, dates):
    print(name.title())
    print(I_LABEL)
    print('\t'.join(ID_CATS_ABBR))
    print('\t'.join([str(v) for v in venn]))
    print(D_LABEL)
    date_output(dates)


def date_output(dates):
    print("Date\tCount")
    for i, d in enumerate(sorted(dates)):
        label = DATE_LABELS[i] if i < 2 else d
        print(f'{label}\t{dates[d]}')
    return dates


def get_dates(record):
    for tag, code in (('260', 'c'), ('264', 'c'), ('362', 'a')):
        for field in record.get_fields(tag):
            if subfields := field.get_subfields(code):
                if m := RE_DATE.findall(subfields[0]):
                    return m
    # Date not found in fields, try 008
    if dates := record['008'].value():
        if m := RE_DATE.findall(dates[7:15].replace('u', '0')):
            return m
    return None


def marc_extract(filenames, args):
    """
    Extract identifier categories and year of publication histogram data
    from each MARC file in one pass.
    """
    # A: ISBN, B: LCCN, C: OCLC
    thisyear = datetime.now().year
    i = 0

    for filename in filenames:
        categories = [0] * 8
        dates = {0: 0, BIN_EARLY: 0}
        print(filename)
        with open(filename, 'rb') as marcdata:
            records = MARCReader(marcdata, to_unicode=True, permissive=True, hide_utf8_warnings=args.quiet)
            for record in records:
                if not record:
                    continue
                control = record['001'].value()
                isbns = []
                for f in record.get_fields('020'):
                    a = f.get_subfields('a', 'z')
                    if a:
                        isbns += a
                fields = record.get_fields('010')
                lccn = fields[0] if fields else None
                oclc = record.get_fields('035')
                oclc = [v for v in oclc if RE_OCLC.match(v.value())]
                date = get_dates(record)
                cat = bool(isbns) + bool(lccn) * 2 + bool(oclc) * 4
                categories[cat] += 1
                year = None
                if date:
                    year = max([0] + [int(v) for v in date if int(v) <= thisyear])
                    if year > BIN_NORMAL:
                        dbin = (year // BINSIZE) * BINSIZE
                        if dates.get(dbin):
                            dates[dbin] += 1
                        else:
                            dates[dbin] = 1
                    elif year > BIN_EARLY:
                        dates[BIN_EARLY] += 1
                    else:
                        year = None
                if not year:
                    dates[0] += 1
                i += 1
                if args.debug and i > LIMIT:
                    break
        yield filename, categories, dates


def tsv_import(filename):
    """
    Import category data from a TSV file for plotting.
    """
    with open(filename) as tsv:
        read_tsv = csv.reader(tsv, delimiter='\t')
        name = next(read_tsv)[0]
        id_title, i_labels = next(read_tsv), next(read_tsv)
        categories = [int(v) for v in next(read_tsv)]
        date_title, d_labels = next(read_tsv), next(read_tsv)
        dates = {}
        for i, row in enumerate(read_tsv):
            if not row:
                continue
            if i < 2:
                k = (0, BIN_EARLY)[i]
            else:
                k = int(row[0])
            dates[k] = int(row[1])
    return name, categories, dates


def value_formatter(v):
    """
    ``subset_label_formatter`` function to be passed to venn3() to format the value
    labels that describe the size of each subset.
    """
    return format(v, ',')


def plot(name, categories, dates, values=True, other=True, scale=1):
    """
    Output plot to <name>.png
    """
    sdates = sorted(dates)
    bins = []
    if len(sdates) > 2:
        plots = 2
        bins = [0, BIN_EARLY] + [sdates[2] + BINSIZE * i for i in range((sdates[-1] - sdates[2]) // BINSIZE)]
    else:
        plots = 1

    fig, axes = plt.subplots(plots, 1)
    formatter = value_formatter if values else lambda v: ''

    if plots == 2:
        ax_ids = axes[0]
        ax_dates = axes[1]
    else:
        ax_ids = axes
        ax_dates = None

    colors = ('red', 'green', 'blue') # ISBN, LCCN, OCN
    label_colors = ('#c00000', '#007000', '#0000c0') # slightly darker

    venn = venn3(
            subsets=categories[1:],
            set_labels=('ISBN', 'LCCN', 'OCN'),
            set_colors=colors,
            ax=ax_ids,
            normalize_to=scale,
            subset_label_formatter=formatter,
    )

    # Style values
    for text in venn.subset_labels:
        if text is not None:
            text.set_fontsize(8)

    # Style bib. identifier labels
    for text, c in zip(venn.set_labels, label_colors):
        if text is not None:
            text.set_color(c)
            text.set_fontweight('normal')
            text.set_fontsize(12)

    # Draw an Other/No ID circle, if there are any
    if other and categories[0] > 0:
        # A single file may have no identifiers even if the collection has some.
        identified = sum(categories[1:])
        noid = categories[0] / identified if identified else 1
        r = np.sqrt(noid / np.pi)
        x, y = (0.8 + r, -0.2)
        ax_ids.annotate(formatter(categories[0]), xy=(min(2, x), max(-0.5, y)))
        ax_ids.annotate(ID_CATS[0], xy=(min(2, x), max(-0.5, y - r)), fontsize=10, ha='left', va='top')

        circle = plt.Circle((x, y), r, color='silver')
        ax_ids.add_patch(circle)


    plt.suptitle(name, fontsize=16, fontweight='bold')
    ax_ids.set_title(I_LABEL, fontsize=14)
    ax_ids.set_xlim(-1, 2)
    if ax_dates:
        bars = axes[1].bar(range(len(dates)), [dates[k] for k in sdates], width=1, edgecolor='k')
        axes[1].set_xticks(range(len(dates)))
        axes[1].set_xticklabels(DATE_LABELS + sdates[2:], rotation=60)
        axes[1].set_title(D_LABEL, fontsize=14, loc='left')
        axes[1].set_ylabel('records', fontstyle='italic')
        axes[1].yaxis.get_major_locator().set_params(integer=True)
        axes[1].yaxis.set_major_formatter(StrMethodFormatter('{x:,.0f}'))
        axes[1].grid(axis='y', which='major', color='lightgrey', linewidth=0.5)
        axes[1].set_axisbelow(True)  # gridlines _behind_ bars
        axes[1].bar_label(bars, labels=[f'{v:,.0f}' for v in bars.datavalues], label_type='center', fontsize=8)

    outfile = f'{name}.png'
    print(f'Writing image output to "{outfile}"')
    plt.savefig(outfile)
    plt.close(fig)


def summarise_records(name, cats):
    def catsum(*positions):
        return sum(cats[c] for c in positions)

    def pprint(label, category, total):
        # percentage print (tsv)
        print('\t'.join([
            label,
            str(category).rjust(len(str(total))),
            f'{category/total:.2%}'.rjust(7)]))
 
    records = sum(cats)
    if records:
        print(f'\nSummary for {name}:')
        print('Record counts for bibliographic identifiers present in this collection:')

        noid = cats[0]
        isbn = catsum(1, 3, 5, 7)
        lccn = catsum(2, 3, 6, 7)
        oclc = catsum(4, 5, 6, 7)
        pprint('Total:', records, records)
        pprint('ISBN:', isbn, records)
        pprint('LCCN:', lccn, records)
        pprint('OCN :', oclc, records)
        pprint('No Id:', noid, records)
        print()


def report(name, categories, dates, args):
    output_tsv(name, categories, dates)
    summarise_records(name, categories)
    plot(name, categories, dates, values=not args.no_values, other=not args.no_other, scale=args.scale)


def main(argv=None):
    parser = argparse.ArgumentParser(description=ABOUT, allow_abbrev=True)
    parser.add_argument('--debug', '-d', help='Turn on debug output', action='store_true')
    parser.add_argument('--quiet', '-q', help='Suppress pymarc reader warnings', action='store_true')
    parser.add_argument('--title', '-t', help='Title')
    source = parser.add_mutually_exclusive_group()
    source.add_argument('filename', nargs='?', type=Path, help='Process just this MARC file')
    source.add_argument('--import', '-i', help='Import data from tsv', dest='import_')
    source.add_argument('--per-file', action='store_true', help='Also report each .mrc file separately')
    parser.add_argument('--no-values', help='Suppress values on Venn diagram', action='store_true')
    parser.add_argument('--no-other', help='Suppress Other/No-ID circle on Venn diagram', action='store_true')
    parser.add_argument('--scale', '-s', help='Scale factor (area)', type=float, default=1.0)
    args = parser.parse_args(argv)

    if args.import_:
        print(f"Import data from {args.import_}...")
        name, categories, dates = tsv_import(args.import_)
        report(args.title or name, categories, dates, args)
        return

    if args.filename:
        if not args.filename.is_file():
            parser.error(f'Not a file: {args.filename}')
        filenames = [args.filename]
        name = args.title or args.filename.stem
    else:
        filenames = sorted(path for path in Path('.').glob('*.mrc') if path.is_file())
        if not filenames:
            parser.error('No .mrc files found in the current directory')
        name = args.title or Path.cwd().name.title()

    print("Extract data from MARC records...")
    categories = [0] * 8
    dates = Counter()
    for filename, counts, years in marc_extract(filenames, args):
        if args.per_file:
            report(f'{name} - {filename.stem}', counts, years, args)
        categories = [a + b for a, b in zip(categories, counts)]
        dates.update(years)
    report(name, categories, dates, args)


if __name__ == '__main__':
    main()

