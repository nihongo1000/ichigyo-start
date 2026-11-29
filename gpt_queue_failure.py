"""検査・採点の不合格を復元済み記録に反映する。同一実行IDの再試行は1回と数える。"""
import argparse
import csv
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo


FAILURE_HEADER = ['キーワード', '実行ID', '失敗回数', '理由', '日時']
REJECTED_HEADER = ['キーワード', '外した理由', '日付']


def read_rows(path, default=None):
    if default is not None and not path.exists():
        return [default]
    with path.open(encoding='utf-8-sig', newline='') as file:
        return list(csv.reader(file))


def write_rows(path, rows):
    temporary = path.with_suffix('.tmp')
    with temporary.open('w', encoding='utf-8', newline='') as file:
        csv.writer(file).writerows(rows)
    temporary.replace(path)


def record_failure(state, keyword, run_id, reason, *, now):
    queue = state / 'wp_auto' / 'keywords_queue.csv'
    history = queue.with_name('keyword_failures.csv')
    rejected = queue.with_name('keywords_rejected.csv')
    queue_rows = read_rows(queue)
    attempts = read_rows(history, FAILURE_HEADER)
    if not queue_rows or queue_rows[0][0] != 'キーワード' or attempts[0] != FAILURE_HEADER:
        raise ValueError('記録の列が一致しません。')
    matching = [row for row in attempts[1:] if row[0] == keyword]
    if any(row[1] == run_id for row in matching):
        return 'ALREADY_RECORDED', len(matching), len(queue_rows) - 1
    if sum(row[0] == keyword for row in queue_rows[1:]) != 1:
        raise ValueError('対象語が予定に一意にありません。')
    count = len(matching) + 1
    pending = [row for row in queue_rows[1:] if row[0] != keyword]
    if count == 1:
        pending.extend(row for row in queue_rows[1:] if row[0] == keyword)
        outcome = 'DEFERRED'
    else:
        rows = read_rows(rejected, REJECTED_HEADER)
        if rows[0] != REJECTED_HEADER:
            raise ValueError('見送り記録の列が一致しません。')
        reasons = '／'.join([row[3] for row in matching] + [reason])
        rows.append([keyword, f'検査・採点不合格{count}回で見送り：{reasons}', now.date().isoformat()])
        write_rows(rejected, rows)
        outcome = 'REJECTED'
    attempts.append([keyword, run_id, count, reason, now.isoformat(timespec='minutes')])
    write_rows(history, attempts)
    write_rows(queue, [queue_rows[0], *pending])
    return outcome, count, len(pending)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('state', type=Path)
    parser.add_argument('--keyword', required=True)
    parser.add_argument('--run-id', required=True)
    parser.add_argument('--reason', required=True)
    args = parser.parse_args()
    if not all(value.strip() for value in (args.keyword, args.run_id, args.reason)):
        parser.error('対象語、実行ID、理由を指定してください。')
    try:
        outcome, failures, remaining = record_failure(
            args.state, args.keyword, args.run_id, args.reason, now=datetime.now(ZoneInfo('Asia/Tokyo'))
        )
    except (OSError, ValueError, IndexError):
        raise SystemExit('QUEUE_FAILURE_NG 予定と失敗記録を確認してください。') from None
    print(f'QUEUE_FAILURE_{outcome} failures={failures} remaining={remaining}')


if __name__ == '__main__':
    main()
