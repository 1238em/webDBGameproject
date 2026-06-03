# session은 자유 이용권 같은 개념
from flask import Flask, request, redirect, render_template, session, jsonify
import sqlite3
import random
from datetime import datetime

app = Flask(__name__)
app.secret_key = '12345'


def get_db():
    conn = sqlite3.connect('game.db')
    cursor = conn.cursor()
    return conn, cursor


def init_db():
    conn, cursor = get_db()
    # 1. 게시판 테이블
    cursor.execute('''CREATE TABLE IF NOT EXISTS posts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT,
        content TEXT,
        author TEXT,
        date TEXT,
        views INTEGER DEFAULT 0
    )''')

    # 2. 유저 테이블
    cursor.execute('''CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT,
        password TEXT,
        role TEXT DEFAULT 'user'
    )''')

    # 3. 지뢰찾기 명예의 전당 테이블 (board.db 내부에 함께 생성)
    cursor.execute('''CREATE TABLE IF NOT EXISTS ms_scores (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT NOT NULL,
        difficulty TEXT NOT NULL,
        time_seconds INTEGER NOT NULL,
        comment TEXT DEFAULT '지뢰찾기 마스터!',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )''')

    cursor.execute('SELECT COUNT(*) FROM users')
    count = cursor.fetchone()[0]
    if count == 0:
        cursor.execute(
            "INSERT INTO users (username, password, role) VALUES (?, ?, ?)",
            ('admin', '1225', 'admin')
        )

    # 4. 스도쿠 점수 테이블 생성 코드
    cursor.execute('''
            CREATE TABLE IF NOT EXISTS sd_scores (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT,
                level TEXT,
                score INTEGER,
                comment TEXT,
                date TEXT
            )
        ''')
    conn.commit()
    conn.close()


init_db()

# 지뢰찾기 인게임 엔진 & 난이도 고정 세팅
GAME_BOARD = []
TOTAL_SAFE_CELLS = 0
IS_FIRST_CLICK = True

# 초급 8x8/10, 중급 13x13/30, 고급 20x20/60
DIFFICULTY_SETTINGS = {
    'easy': {'size': 8, 'mines': 10},
    'medium': {'size': 13, 'mines': 30},
    'hard': {'size': 20, 'mines': 60}
}


def create_minesweeper_board(size, mine_count, first_r, first_c):
    global TOTAL_SAFE_CELLS
    board = [[0 for _ in range(size)] for _ in range(size)]
    mines_placed = 0
    while mines_placed < mine_count:
        r = random.randint(0, size - 1)
        c = random.randint(0, size - 1)
        if board[r][c] == -1 or (r == first_r and c == first_c):
            continue
        board[r][c] = -1
        mines_placed += 1

    TOTAL_SAFE_CELLS = (size * size) - mine_count
    dr = [-1, 1, 0, 0, -1, -1, 1, 1]
    dc = [0, 0, -1, 1, -1, 1, -1, 1]

    for r in range(size):
        for c in range(size):
            if board[r][c] == -1: continue
            count = 0
            for i in range(8):
                nr, nc = r + dr[i], c + dc[i]
                if 0 <= nr < size and 0 <= nc < size and board[nr][nc] == -1:
                    count += 1
            board[r][c] = count
    return board


# 1. 지뢰찾기 라우트 & 세션 기반 CRUD API
@app.route('/minesweeper/')
def minesweeper_index():
    if 'username' not in session:
        return redirect('/login/')

    global IS_FIRST_CLICK, GAME_BOARD
    IS_FIRST_CLICK = True

    diff = request.args.get('diff', 'easy')
    if diff not in DIFFICULTY_SETTINGS: diff = 'easy'
    setting = DIFFICULTY_SETTINGS[diff]

    GAME_BOARD = [[0 for _ in range(setting['size'])] for _ in range(setting['size'])]
    TOTAL_SAFE_CELLS = (setting['size'] * setting['size']) - setting['mines']

    return render_template('game.html', size=setting['size'], total_safe=TOTAL_SAFE_CELLS, current_diff=diff)

@app.route('/minesweeper/click')
def minesweeper_click():
    if 'username' not in session:
        return jsonify({'status': 'error', 'message': '로그인이 필요합니다.'}), 403

    global IS_FIRST_CLICK, GAME_BOARD
    row = int(request.args.get('row'))
    col = int(request.args.get('col'))
    diff = request.args.get('diff', 'easy')

    if IS_FIRST_CLICK:
        setting = DIFFICULTY_SETTINGS[diff]
        GAME_BOARD = create_minesweeper_board(setting['size'], setting['mines'], row, col)
        IS_FIRST_CLICK = False

    target = GAME_BOARD[row][col]
    if target == -1:
        return jsonify({'status': 'gameover', 'cell': '💣', 'full_board': GAME_BOARD})
    else:
        return jsonify({'status': 'safe', 'cell': str(target)})


# 1-1. 지뢰찾기 세션 기반 스코어 등록 [Create]
@app.route('/minesweeper/api/score', methods=['POST'])
def add_ms_score():
    if 'username' not in session: return jsonify({'status': 'error'}), 403
    data = request.json
    username = session['username']
    difficulty = data.get('difficulty', 'easy')
    time_seconds = data.get('time_seconds')

    comment = data.get('comment', '지뢰찾기 마스터!')
    if comment and len(comment) > 30:
        comment = comment[:30]  # 30자가 넘으면 잘라버립니다.

    conn, cursor = get_db()
    cursor.execute(
        'INSERT INTO ms_scores (username, difficulty, time_seconds) VALUES (?, ?, ?)',
        (username, difficulty, time_seconds)
    )
    conn.commit()
    conn.close()
    return jsonify({'status': 'success'})


# 1-2. 지뢰찾기 랭킹 리스트 조회 [Read]
@app.route('/minesweeper/api/ranks')
def get_ms_ranks():
    diff = request.args.get('diff', 'easy')
    conn, cursor = get_db()
    # 필요한 데이터(id, username, time_seconds, comment)를 순서대로 조회
    cursor.execute(
        'SELECT id, username, time_seconds, comment FROM ms_scores WHERE difficulty = ? ORDER BY time_seconds ASC LIMIT 5',
        (diff,)
    )
    rows = cursor.fetchall()
    conn.close()

    # 💡 스도쿠와 똑같이 프론트엔드가 row[0], row[1] 방식으로 접근하도록 가공
    ranks = []
    for row in rows:
        ranks.append([
            row[0],  # id
            row[1],  # username
            row[2],  # time_seconds
            row[3]   # comment
        ])
    return jsonify(ranks)


# 1-3. 지뢰찾기 한 줄 평가 수정 [Update]
@app.route('/minesweeper/api/score/update', methods=['POST'])
def update_ms_comment():
    if 'username' not in session:
        return jsonify({'status': 'error', 'message': '로그인이 필요합니다.'}), 403

    data = request.json
    score_id = data.get('id')
    new_comment = data.get('comment', '').strip()

    if not new_comment:
        return jsonify({'status': 'error', 'message': '한 줄 평을 입력해주세요.'}), 400
    if len(new_comment) > 30:
        return jsonify({'status': 'error', 'message': '한 줄 평은 최대 30자까지 가능합니다.'}), 400

    conn, cursor = get_db()
    # 1. 수정하려는 기록의 원래 주인(username)을 먼저 조회
    cursor.execute('SELECT username FROM ms_scores WHERE id = ?', (score_id,))
    row = cursor.fetchone()

    if not row:
        conn.close()
        return jsonify({'status': 'error', 'message': '존재하지 않는 기록입니다.'}), 442

    record_owner = row[0]

    # 2. 권한 검증: 로그인한 사람과 작성자가 같거나, 관리자(admin)인 경우에만 통과!
    if session['username'] == record_owner or session.get('role') == 'admin':
        cursor.execute('UPDATE ms_scores SET comment = ? WHERE id = ?', (new_comment, score_id))
        conn.commit()
        conn.close()
        return jsonify({'status': 'success'})
    else:
        conn.close()
        return jsonify({'status': 'error', 'message': '본인의 기록만 수정할 수 있습니다.'}), 403


# 1-4. 기록 삭제 [Delete]
@app.route('/minesweeper/api/score/delete', methods=['POST'])
def delete_ms_score():
    if 'username' not in session:
        return jsonify({'status': 'error', 'message': '로그인이 필요합니다.'}), 403

    data = request.json
    score_id = data.get('id')

    conn, cursor = get_db()
    # 1. 삭제하려는 기록의 원래 주인(username)을 먼저 조회
    cursor.execute('SELECT username FROM ms_scores WHERE id = ?', (score_id,))
    row = cursor.fetchone()

    if not row:
        conn.close()
        return jsonify({'status': 'error', 'message': '존재하지 않는 기록입니다.'}), 442

    record_owner = row[0]

    # 2. 권한 검증: 로그인한 사람과 작성자가 같거나, 관리자(admin)인 경우에만 통과
    if session['username'] == record_owner or session.get('role') == 'admin':
        cursor.execute('DELETE FROM ms_scores WHERE id = ?', (score_id,))
        conn.commit()
        conn.close()
        return jsonify({'status': 'success'})
    else:
        conn.close()
        return jsonify({'status': 'error', 'message': '본인의 기록만 삭제할 수 있습니다.'}), 403

# 2. 스도쿠 게임 라우트
@app.route('/sudoku/')
def sudoku_game():
    if 'username' not in session:
        return redirect('/login/')
    return render_template('game2.html')

# 2-1. 스도쿠 난이도별 TOP 5 기록 가져오기 API (GET) [Create]
@app.route('/sudoku/api/scores', methods=['POST'])
def save_sudoku_score():
    if 'username' not in session:
        return jsonify({'status': 'error', 'message': '로그인이 필요합니다.'}), 401

    data = request.json
    level = data.get('level')
    score = data.get('score')

    comment = data.get('comment', '스도쿠 마스터!')
    if comment and len(comment) > 30:
        comment = comment[:30]

    import datetime
    current_date = datetime.datetime.now().strftime('%Y-%m-%d %H:%M')

    conn, cursor = get_db() # 공용 get_db() 함수 사용
    cursor.execute('''
        INSERT INTO sd_scores (username, level, score, comment, date)
        VALUES (?, ?, ?, ?, ?)
    ''', (session['username'], level, score, comment, current_date))

    conn.commit()
    conn.close()

    return jsonify({'status': 'success', 'message': '기록이 명예의 전당에 등록되었습니다!'})


# 2-2. 스도쿠 기록 등록 API (POST) [Read]
@app.route('/sudoku/api/scores/<level>', methods=['GET'])
def get_sudoku_scores(level):
    conn, cursor = get_db() # 공용 get_db() 함수 사용

    # 데이터가 꼬이지 않도록 명확하게 sd_scores 테이블의 컬럼만 추출합니다.
    cursor.execute('''
        SELECT id, username, score, comment, date 
        FROM sd_scores 
        WHERE level = ? 
        ORDER BY score ASC LIMIT 5
    ''', (level,))

    rows = cursor.fetchall()
    conn.close()

    # 지뢰찾기와 동일하게 프론트엔드 자바스크립트가 [0], [1] 인덱스로 읽을 수 있도록 배열 형태로 전달
    scores = []
    for row in rows:
        scores.append([
            row[0], # id
            row[1], # username
            row[2], # score (초)
            row[3], # comment
            row[4]  # date
        ])
    return jsonify(scores)


# 2-3. 스도쿠 한 줄 평 수정 API [Update]
@app.route('/sudoku/api/score/update', methods=['POST'])
def update_sudoku_comment():
    if 'username' not in session:
        return jsonify({'status': 'error', 'message': '로그인이 필요합니다.'}), 401

    data = request.json
    score_id = data.get('id')
    new_comment = data.get('comment', '')

    conn, cursor = get_db() # 공용 get_db() 함수 사용
    cursor.execute('SELECT username FROM sd_scores WHERE id = ?', (score_id,))
    row = cursor.fetchone()

    if not row:
        conn.close()
        return jsonify({'status': 'error', 'message': '존재하지 않는 기록입니다.'}), 442

    record_owner = row[0]

    if session['username'] == record_owner or session.get('role') == 'admin':
        cursor.execute('UPDATE sd_scores SET comment = ? WHERE id = ?', (new_comment, score_id))
        conn.commit()
        conn.close()
        return jsonify({'status': 'success', 'message': '한 줄 평이 성공적으로 수정되었습니다.'})
    else:
        conn.close()
        return jsonify({'status': 'error', 'message': '본인의 기록만 수정할 수 있습니다.'}), 403


# 2-4. 스도쿠 기록 삭제 API [Delete]
@app.route('/sudoku/api/score/delete', methods=['POST'])
def delete_sudoku_score():
    if 'username' not in session:
        return jsonify({'status': 'error', 'message': '로그인이 필요합니다.'}), 401

    data = request.json
    score_id = data.get('id')

    conn, cursor = get_db() # 공용 get_db() 함수 사용
    cursor.execute('SELECT username FROM sd_scores WHERE id = ?', (score_id,))
    row = cursor.fetchone()

    if not row:
        conn.close()
        return jsonify({'status': 'error', 'message': '존재하지 않는 기록입니다.'}), 442

    record_owner = row[0]

    if session['username'] == record_owner or session.get('role') == 'admin':
        cursor.execute('DELETE FROM sd_scores WHERE id = ?', (score_id,))
        conn.commit()
        conn.close()
        return jsonify({'status': 'success', 'message': '기록이 명예의 전당에서 삭제되었습니다.'})
    else:
        conn.close()
        return jsonify({'status': 'error', 'message': '본인의 기록만 삭제할 수 있습니다.'}), 403

# 게시판 & 로그인/회원가입 라우트
@app.route('/register/', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        conn, cursor = get_db()
        cursor.execute('SELECT * FROM users WHERE username = ?', (username,))
        user = cursor.fetchone()
        if user:
            conn.close()
            return render_template('register.html', error='이미 존재하는 아이디입니다.', success='')
        cursor.execute('INSERT INTO users (username, password) VALUES (?, ?)', (username, password))
        conn.commit()
        conn.close()
        session['username'] = username
        return render_template('register.html', error='', success='회원가입을 환영합니다!')
    return render_template('register.html', error='', success='')


@app.route('/login/', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        conn, cursor = get_db()
        cursor.execute('SELECT * FROM users WHERE username = ? AND password = ?', (username, password))
        user = cursor.fetchone()
        conn.close()
        if user:
            session['username'] = user[1]
            session['role'] = user[3]
            if user[3] == 'admin':
                return redirect('/admin/')
            else:
                return redirect('/')
        else:
            return render_template('login.html', error='아이디 또는 비밀번호가 틀렸습니다.')
    return render_template('login.html', error='')


@app.route('/logout/')
def logout():
    session.pop('username', None)
    return redirect('/')


@app.route('/admin/')
def admin():
    if 'username' not in session: return redirect('/login/')
    if session.get('role') != 'admin': return redirect('/')
    conn, cursor = get_db()
    cursor.execute('SELECT * FROM users')
    users = cursor.fetchall()
    cursor.execute('SELECT * FROM posts ORDER BY id DESC')
    posts = cursor.fetchall()
    cursor.execute('SELECT COUNT(*) FROM users')
    userCount = cursor.fetchone()[0]
    cursor.execute('SELECT COUNT(*) FROM posts')
    postCount = cursor.fetchone()[0]
    conn.close()
    return render_template('admin.html', users=users, posts=posts, userCount=userCount, postCount=postCount)


@app.route('/admin/delete/<id>/')
def admin_delete(id):
    if session.get('role') != 'admin': return redirect('/')
    conn, cursor = get_db()
    cursor.execute('DELETE FROM users WHERE id = ?', (id,))
    conn.commit()
    conn.close()
    return redirect('/admin/')


@app.route('/admin/role/<id>/')
def admin_role(id):
    if session.get('role') != 'admin':
        return redirect('/')

    conn, cursor = get_db()

    # 변경하려는 대상 유저 조회
    cursor.execute('SELECT username, role FROM users WHERE id = ?', (id,))
    target_user = cursor.fetchone()

    if not target_user:
        conn.close()
        return redirect('/admin/')

    target_username = target_user[0]
    target_current_role = target_user[1]

    # [보안 추가] 대상이 최고 관리자('admin') 계정이라면 권한 변경을 무조건 무시하고 튕겨냄
    if target_username == 'admin':
        conn.close()
        return redirect('/admin/')

    # 일반 유저나 서브 관리자의 권한만 토글 가능
    new_role = 'admin' if target_current_role == 'user' else 'user'
    cursor.execute('UPDATE users SET role=? WHERE id=?', (new_role, id))
    conn.commit()
    conn.close()

    # 본인이 스스로를 강등한 경우 실시간 추방 로직
    if target_username == session.get('username') and new_role == 'user':
        session['role'] = 'user'
        return redirect('/')

    return redirect('/admin/')


@app.route('/admin/post/delete/<id>/')
def admin_post_delete(id):
    if session.get('role') != 'admin': return redirect('/')
    conn, cursor = get_db()
    cursor.execute('DELETE FROM posts WHERE id = ?', (id,))
    conn.commit()
    conn.close()
    return redirect('/admin/')


# [Index] 메인 게시판
@app.route('/')
def index():
    if 'username' not in session: return redirect('/login/')
    conn, cursor = get_db()
    cursor.execute('SELECT COUNT(*) FROM posts')
    count = cursor.fetchone()[0]
    keyword = request.args.get('keyword', '')
    if keyword:
        cursor.execute('SELECT * FROM posts WHERE title LIKE ? ORDER BY id DESC', ('%' + keyword + '%',))
    else:
        cursor.execute('SELECT * FROM posts ORDER BY id DESC')
    posts = cursor.fetchall()
    conn.close()

    if keyword and len(posts) == 0:
        searchResult = f'<p>"{keyword}" 검색 결과가 없습니다.</p>'
    elif not keyword:
        searchResult = '검색어를 입력해주세요.'
    else:
        searchResult = ''

    postList = ''
    for post in posts:
        postList += f'''
        <tr>
            <td>{post[0]}</td>
            <td><a href="/detail/{post[0]}/">{post[1]}</a></td>
            <td>{post[3]}</td>
            <td>{post[4]}</td>
            <td>{post[5]}</td>
        </tr>
        '''
    return render_template('index.html', count=count, keyword=keyword, searchResult=searchResult, postList=postList)


@app.route('/detail/<id>/')
def detail(id):
    conn, cursor = get_db()
    cursor.execute('UPDATE posts SET views = views + 1 WHERE id = ?', (id,))
    conn.commit()
    cursor.execute('SELECT * FROM posts WHERE id = ?', (id,))
    post = cursor.fetchone()
    conn.close()
    return render_template('detail.html', post=post)


@app.route('/create/', methods=['GET', 'POST'])
def create():
    if 'username' not in session: return redirect('/login/')
    if request.method == 'POST':
        title = request.form['title']
        content = request.form['content']
        author = request.form['author']
        date = datetime.now().strftime('%Y-%m-%d')
        conn, cursor = get_db()
        cursor.execute('INSERT INTO posts (title, content, author, date) VALUES (?, ?, ?, ?)',
                       (title, content, author, date))
        conn.commit()
        conn.close()
        return redirect('/')
    return render_template('create.html')


@app.route('/update/<id>/', methods=['GET', 'POST'])
def update(id):
    if 'username' not in session: return redirect('/login/')
    conn, cursor = get_db()
    if request.method == 'POST':
        title = request.form['title']
        content = request.form['content']
        author = request.form['author']
        cursor.execute('UPDATE posts SET title=?, content=?, author=? WHERE id = ?', (title, content, author, id))
        conn.commit()
        conn.close()
        return redirect(f'/detail/{id}/')
    cursor.execute('SELECT * FROM posts WHERE id = ?', (id,))
    post = cursor.fetchone()
    conn.close()
    return render_template('update.html', post=post)


@app.route('/delete/<id>/')
def delete(id):
    if 'username' not in session: return redirect('/login/')
    conn, cursor = get_db()
    conn.execute('DELETE FROM posts WHERE id = ?', (id,))
    conn.commit()
    cursor.execute('SELECT id FROM posts ORDER BY id LIMIT 1')
    first = cursor.fetchone()
    conn.close()
    return redirect(f'/detail/{first[0]}/') if first else redirect('/empty/')


@app.route('/empty/')
def empty():
    return render_template('empty.html')


# if __name__ == '__main__':
   # app.run(debug=True, port=8000)