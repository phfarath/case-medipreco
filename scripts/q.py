"""Executa SQL no base.sqlite e imprime o resultado em tabela. Uso: python3 q.py "SQL; SQL; ..." """
import sqlite3, sys, os
DB = os.path.join(os.path.dirname(__file__), '..', 'input', 'base.sqlite')
c = sqlite3.connect(DB)
for stmt in [s.strip() for s in sys.argv[1].split(';') if s.strip()]:
    cur = c.execute(stmt)
    cols = [d[0] for d in cur.description]
    rows = cur.fetchall()
    w = [max(len(str(x)) for x in [col] + [r[i] for r in rows]) for i, col in enumerate(cols)]
    print('-- ' + stmt.replace('\n', ' ')[:150])
    print(' | '.join(str(col).ljust(w[i]) for i, col in enumerate(cols)))
    for r in rows:
        print(' | '.join(str(x).ljust(w[i]) for i, x in enumerate(r)))
    print()
