"""検査・採点の不合格を復元済み記録に反映する。同一実行IDの再試行は1回と数える。

--hold を付けると、1回目の不合格の本文を暗号化記録の中に控え、語は予定の先頭に残す。
次の回はその控えを直して出す。控えのある語がまた落ちたら、控えを消して従来どおり数える。
"""
import argparse
import csv
import hashlib
import shutil
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo


FAILURE_HEADER = ['キーワード', '実行ID', '失敗回数', '理由', '日時']
REJECTED_HEADER = ['キーワード', '外した理由', '日付']
HELD_HEADER = ['キーワード', '実行ID', '本文', '止まった検査', '理由', '日時']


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


def held_paths(state):
    folder = state / 'wp_auto' / 'held_articles'
    return folder, folder / 'held.csv'


def held_row(state, keyword):
    _, index = held_paths(state)
    if not index.exists():
        return None
    rows = read_rows(index)
    if rows[0] != HELD_HEADER:
        raise ValueError('控えの記録の列が一致しません。')
    return next((row for row in rows[1:] if row[0] == keyword), None)


def drop_held(state, keyword):
    folder, index = held_paths(state)
    if not index.exists():
        return False
    rows = read_rows(index)
    if rows[0] != HELD_HEADER:
        raise ValueError('控えの記録の列が一致しません。')
    keep = [row for row in rows[1:] if row[0] != keyword]
    for row in rows[1:]:
        if row[0] == keyword:
            (folder / row[2]).unlink(missing_ok=True)
    write_rows(index, [HELD_HEADER, *keep])
    return len(keep) != len(rows) - 1


def hold_article(state, keyword, run_id, reason, article, step, *, now):
    """1回目の不合格の本文を控える。控え済みの語なら控えを消して従来の失敗記録へ回す。"""
    if held_row(state, keyword):
        drop_held(state, keyword)
        return record_failure(state, keyword, run_id, reason, now=now)
    queue_rows = read_rows(state / 'wp_auto' / 'keywords_queue.csv')
    if sum(row[0] == keyword for row in queue_rows[1:]) != 1:
        raise ValueError('対象語が予定に一意にありません。')
    data = Path(article).read_bytes()
    if not data.strip():
        raise ValueError('控える本文が空です。')
    folder, index = held_paths(state)
    folder.mkdir(parents=True, exist_ok=True)
    name = hashlib.sha256(keyword.encode('utf-8')).hexdigest()[:16] + '.html'
    shutil.copyfile(article, folder / name)
    rows = read_rows(index, HELD_HEADER)
    rows.append([keyword, run_id, name, step, reason, now.isoformat(timespec='minutes')])
    write_rows(index, rows)
    return 'HELD', 0, len(queue_rows) - 1


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('state', type=Path)
    parser.add_argument('--keyword', required=True)
    parser.add_argument('--run-id', required=True)
    parser.add_argument('--reason', default='')
    parser.add_argument('--hold', type=Path, help='不合格の最終本文。暗号化記録の中に控えて次の回に直す')
    parser.add_argument('--step', default='', help='止まった検査（文章検査・独立採点など）')
    parser.add_argument('--done', action='store_true', help='控えを直して保存できたので控えを消す')
    args = parser.parse_args()
    now = datetime.now(ZoneInfo('Asia/Tokyo'))
    if args.done:
        try:
            dropped = drop_held(args.state, args.keyword)
        except (OSError, ValueError, IndexError):
            raise SystemExit('QUEUE_FAILURE_NG 控えの記録を確認してください。') from None
        print('HELD_DONE' if dropped else 'HELD_NONE')
        return
    if not all(value.strip() for value in (args.keyword, args.run_id, args.reason)):
        parser.error('対象語、実行ID、理由を指定してください。')
    try:
        if args.hold:
            outcome, failures, remaining = hold_article(
                args.state, args.keyword, args.run_id, args.reason, args.hold, args.step or '不明', now=now)
        else:
            outcome, failures, remaining = record_failure(
                args.state, args.keyword, args.run_id, args.reason, now=now)
    except (OSError, ValueError, IndexError):
        raise SystemExit('QUEUE_FAILURE_NG 予定と失敗記録を確認してください。') from None
    print(f'QUEUE_FAILURE_{outcome} failures={failures} remaining={remaining}')


if __name__ == '__main__':
    main()
