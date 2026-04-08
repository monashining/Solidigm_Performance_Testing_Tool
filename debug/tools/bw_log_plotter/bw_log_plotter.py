#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
FIO Bandwidth Log Plotter
Analyze and visualize FIO bw_log data.
"""

import os
import sys
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from datetime import datetime, timedelta
import argparse
import glob
import re

# Configure fonts (use common sans-serif, fallback handles Unicode if needed)
plt.rcParams['font.sans-serif'] = ['DejaVu Sans', 'SimHei']
plt.rcParams['axes.unicode_minus'] = False

def parse_bw_log_file(file_path):
    """
    Parse FIO bw_log file and return DataFrame with timestamp/bandwidth.
    """
    try:
        with open(file_path, 'r') as f:
            lines = f.readlines()

        data = []
        start_time = None

        for i, line in enumerate(lines):
            line = line.strip()
            if not line or line.startswith('#'):
                continue

            parts = line.split(',')
            if len(parts) >= 2:
                try:
                    timestamp = int(parts[0])
                    bandwidth = float(parts[1])

                    if start_time is None:
                        start_time = timestamp

                    relative_time = (timestamp - start_time) / 1000.0

                    data.append({
                        'timestamp': timestamp,
                        'relative_time': relative_time,
                        'bandwidth': bandwidth,
                        'direction': parts[2] if len(parts) > 2 else 'write',
                        'block_size': parts[3] if len(parts) > 3 else 'unknown'
                    })
                except ValueError:
                    continue

        if not data:
            print(f"⚠️ No valid data found in {file_path}")
            return None

        df = pd.DataFrame(data)
        print(f"✅ Parsed {file_path}: {len(df)} samples")
        return df

    except Exception as e:
        print(f"❌ Failed to parse {file_path}: {e}")
        return None

def plot_bandwidth_data(df, title, output_file=None):
    """Plot bandwidth trend chart."""
    if df is None or df.empty:
        print("❌ No data to plot")
        return False

    plt.figure(figsize=(12, 8))
    plt.plot(df['relative_time'], df['bandwidth'], linewidth=2, alpha=0.8)

    avg_bw = df['bandwidth'].mean()
    max_bw = df['bandwidth'].max()
    min_bw = df['bandwidth'].min()

    plt.axhline(y=avg_bw, color='red', linestyle='--', alpha=0.7,
                label=f'Average: {avg_bw:.2f} MB/s')

    plt.title(f'{title}\nBandwidth Trend', fontsize=16, fontweight='bold')
    plt.xlabel('Time (s)', fontsize=12)
    plt.ylabel('Bandwidth (MB/s)', fontsize=12)
    plt.grid(True, alpha=0.3)
    plt.legend()

    stats_text = f'Max: {max_bw:.2f} MB/s\nMin: {min_bw:.2f} MB/s\nSamples: {len(df)}'
    plt.text(0.02, 0.98, stats_text, transform=plt.gca().transAxes,
             verticalalignment='top', bbox=dict(boxstyle='round', facecolor='wheat', alpha=0.8))

    plt.tight_layout()

    if output_file:
        plt.savefig(output_file, dpi=300, bbox_inches='tight')
        print(f"📊 Plot saved to: {output_file}")
    else:
        plt.show()

    plt.close()
    return True

def plot_multiple_logs(log_files, output_dir=None):
    """Plot comparison chart for multiple log files."""
    if not log_files:
        print("❌ No log files provided")
        return False

    all_data = {}
    for log_file in log_files:
        df = parse_bw_log_file(log_file)
        if df is not None:
            filename = os.path.basename(log_file)
            all_data[filename] = df

    if not all_data:
        print("❌ No valid data to plot")
        return False

    plt.figure(figsize=(15, 10))

    colors = plt.cm.tab10(range(len(all_data)))

    for i, (filename, df) in enumerate(all_data.items()):
        label = filename.replace('_bw.log', '').replace('_', ' ')

        plt.plot(df['relative_time'], df['bandwidth'],
                 linewidth=2, alpha=0.8, color=colors[i], label=label)

        avg_bw = df['bandwidth'].mean()
        print(f"📊 {label}: Average {avg_bw:.2f} MB/s")

    plt.title('FIO Bandwidth Comparison', fontsize=16, fontweight='bold')
    plt.xlabel('Time (s)', fontsize=12)
    plt.ylabel('Bandwidth (MB/s)', fontsize=12)
    plt.grid(True, alpha=0.3)
    plt.legend(bbox_to_anchor=(1.05, 1), loc='upper left')

    plt.tight_layout()

    if output_dir:
        output_file = os.path.join(output_dir, 'bandwidth_comparison.png')
        plt.savefig(output_file, dpi=300, bbox_inches='tight')
        print(f"📊 Comparison plot saved to: {output_file}")
    else:
        plt.show()

    plt.close()
    return True

def find_bw_log_files(directory):
    """Find *_bw.log files under given directory."""
    pattern = os.path.join(directory, "**", "*_bw.log")
    log_files = glob.glob(pattern, recursive=True)

    if log_files:
        print(f"🔍 Found {len(log_files)} bw_log files under {directory}:")
        for log_file in log_files:
            print(f"  - {log_file}")
    else:
        print(f"⚠️ No bw_log files found under {directory}")

    return log_files

def main():
    """CLI entry point."""
    parser = argparse.ArgumentParser(description='FIO Bandwidth Log Plotter')
    parser.add_argument('--input', '-i', help='Input bw_log file or directory')
    parser.add_argument('--output', '-o', help='Output plot file or directory')
    parser.add_argument('--title', '-t', help='Plot title')
    parser.add_argument('--compare', '-c', action='store_true', help='Compare mode (multi-file plot)')

    args = parser.parse_args()

    print("FIO Bandwidth Log Plotter")
    print("=" * 40)

    if not args.input:
        args.input = "."
        print("🔍 Using current directory as input")

    if os.path.isfile(args.input):
        print(f"📁 Processing single file: {args.input}")

        df = parse_bw_log_file(args.input)
        if df is not None:
            title = args.title or os.path.basename(args.input)
            output_file = args.output or f"{os.path.splitext(args.input)[0]}_plot.png"

            plot_bandwidth_data(df, title, output_file)

    elif os.path.isdir(args.input):
        print(f"📁 Processing directory: {args.input}")

        log_files = find_bw_log_files(args.input)

        if args.compare and len(log_files) > 1:
            print("📊 Compare mode: plotting multiple files together")
            plot_multiple_logs(log_files, args.output)
        else:
            for log_file in log_files:
                print(f"\n📊 Processing file: {log_file}")

                df = parse_bw_log_file(log_file)
                if df is not None:
                    title = os.path.basename(log_file)
                    if args.output:
                        output_file = os.path.join(args.output, f"{os.path.splitext(os.path.basename(log_file))[0]}_plot.png")
                    else:
                        output_file = f"{os.path.splitext(log_file)[0]}_plot.png"

                    plot_bandwidth_data(df, title, output_file)

    else:
        print(f"❌ Input path not found: {args.input}")
        return 1

    print("\n✅ Done")
    return 0

if __name__ == "__main__":
    sys.exit(main())
