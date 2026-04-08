import csv
import glob
import os

def merge_summaries(results_dir, output_csv):
    summary_files = glob.glob(os.path.join(results_dir, '**', '*summary*.csv'), recursive=True)
    with open(output_csv, 'w', newline='') as fout:
        writer = None
        for file in summary_files:
            with open(file, 'r') as fin:
                reader = csv.reader(fin)
                header = next(reader)
                if writer is None:
                    writer = csv.writer(fout)
                    writer.writerow(header)
                for row in reader:
                    writer.writerow(row)
    print(f"已彙整 summary 至 {output_csv}")

if __name__ == "__main__":
    # 預設將所有 results/ 下的 summary 彙整到 analysis/all_test_summary.csv
    os.makedirs("analysis", exist_ok=True)
    merge_summaries('results', 'analysis/all_test_summary.csv') 