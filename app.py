import os
from datetime import date, datetime, timedelta
from flask import Flask, render_template, request, jsonify, redirect, url_for, flash
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import text

app = Flask(__name__)
app.secret_key = 'theater-booking-secret-key-2024'

# ========== 数据库配置（请修改密码） ==========
DB_USER = os.environ.get('DB_USER', 'root')
DB_PASSWORD = os.environ.get('DB_PASS', 'bfy5589873BX')   # 改成你的MySQL密码
DB_HOST = os.environ.get('DB_HOST', 'localhost')
DB_PORT = os.environ.get('DB_PORT', '3306')
DB_NAME = os.environ.get('DB_NAME', 'theater_booking')

app.config['SQLALCHEMY_DATABASE_URI'] = f'mysql+pymysql://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}?charset=utf8mb4'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
db = SQLAlchemy(app)

# ========== 辅助函数：初始化三天场次和座位（如果不存在） ==========
def init_performance_if_not_exists():
    today = date.today()
    for i in range(3):
        d = today + timedelta(days=i)
        # 检查场次是否存在
        perf = db.session.execute(text("SELECT performance_id FROM performances WHERE performance_date = :d"), {'d': d}).fetchone()
        if not perf:
            # 插入场次
            result = db.session.execute(
                text("INSERT INTO performances (performance_date, show_name, show_time) VALUES (:d, '《经典话剧 — 雷雨》', '19:30:00')"),
                {'d': d}
            )
            perf_id = result.lastrowid
            # 生成150个座位 (A-J排, 每排1-15号)
            for row_ascii in range(65, 75):  # A-J
                row_label = chr(row_ascii)
                for seat_num in range(1, 16):
                    # 票价规则
                    if row_ascii <= 67 and 5 <= seat_num <= 11:
                        seat_type = '贵宾'
                        price = 280.00
                    elif row_ascii >= 72:
                        seat_type = '普通'
                        price = 120.00
                    else:
                        seat_type = '普通'
                        price = 180.00
                    db.session.execute(
                        text("INSERT INTO seats (performance_id, row_label, seat_number, seat_type, price, status) VALUES (:pid, :row, :num, :type, :price, '空闲')"),
                        {'pid': perf_id, 'row': row_label, 'num': seat_num, 'type': seat_type, 'price': price}
                    )
            db.session.commit()
    # 确保至少有一个场次
    first_perf = db.session.execute(text("SELECT performance_id FROM performances ORDER BY performance_date LIMIT 1")).fetchone()
    if not first_perf:
        # 如果完全没数据，手动插入今天
        d = date.today()
        result = db.session.execute(
            text("INSERT INTO performances (performance_date, show_name, show_time) VALUES (:d, '《经典话剧 — 雷雨》', '19:30:00')"),
            {'d': d}
        )
        perf_id = result.lastrowid
        for row_ascii in range(65, 75):
            row_label = chr(row_ascii)
            for seat_num in range(1, 16):
                if row_ascii <= 67 and 5 <= seat_num <= 11:
                    seat_type = '贵宾'; price = 280.00
                elif row_ascii >= 72:
                    seat_type = '普通'; price = 120.00
                else:
                    seat_type = '普通'; price = 180.00
                db.session.execute(
                    text("INSERT INTO seats (performance_id, row_label, seat_number, seat_type, price, status) VALUES (:pid, :row, :num, :type, :price, '空闲')"),
                    {'pid': perf_id, 'row': row_label, 'num': seat_num, 'type': seat_type, 'price': price}
                )
        db.session.commit()

# ========== 路由：首页 ==========
@app.route('/')
def index():
    init_performance_if_not_exists()
    today = date.today()
    performances = []
    for i in range(3):
        d = today + timedelta(days=i)
        perf = db.session.execute(text("""
            SELECT p.performance_id, p.performance_date, p.show_name, p.show_time,
                   COUNT(s.seat_id) AS total_seats,
                   SUM(CASE WHEN s.status = '已订' THEN 1 ELSE 0 END) AS booked_seats,
                   SUM(CASE WHEN s.status = '空闲' THEN 1 ELSE 0 END) AS free_seats,
                   COALESCE(SUM(CASE WHEN s.status = '已订' THEN s.price ELSE 0 END), 0) AS total_revenue
            FROM performances p
            JOIN seats s ON p.performance_id = s.performance_id
            WHERE p.performance_date = :d
            GROUP BY p.performance_id
        """), {'d': d}).fetchone()
        if perf:
            performances.append({
                'performance_id': perf[0],
                'performance_date': perf[1],
                'show_name': perf[2],
                'show_time': str(perf[3]),
                'total_seats': perf[4],
                'booked_seats': perf[5],
                'free_seats': perf[6],
                'total_revenue': float(perf[7]),
                'booking_rate': round(perf[5] / perf[4] * 100, 1) if perf[4] > 0 else 0,
                'day_label': '今天' if i == 0 else ('明天' if i == 1 else '后天'),
                'date_label': d.strftime('%m月%d日'),
            })
    return render_template('index.html', performances=performances)

# ========== 选座页面 ==========
@app.route('/booking/<int:perf_id>')
def booking(perf_id):
    init_performance_if_not_exists()
    perf = db.session.execute(text("SELECT performance_id, performance_date, show_name, show_time FROM performances WHERE performance_id = :pid"), {'pid': perf_id}).fetchone()
    if not perf:
        flash('演出场次不存在', 'error')
        return redirect(url_for('index'))
    seats_raw = db.session.execute(text("""
        SELECT s.seat_id, s.row_label, s.seat_number, s.seat_type, s.price, s.status,
               b.booking_id, a.name AS booked_by, a.phone AS booked_phone
        FROM seats s
        LEFT JOIN bookings b ON s.seat_id = b.seat_id AND b.status = '有效'
        LEFT JOIN audiences a ON b.audience_id = a.audience_id
        WHERE s.performance_id = :pid
        ORDER BY s.row_label, s.seat_number
    """), {'pid': perf_id}).fetchall()
    rows_dict = {}
    for s in seats_raw:
        row = s[1]
        rows_dict.setdefault(row, []).append({
            'seat_id': s[0], 'row_label': s[1], 'seat_number': s[2],
            'seat_type': s[3], 'price': float(s[4]), 'status': s[5],  # 关键：status 为 '空闲' 或 '已订'
            'booking_id': s[6], 'booked_by': s[7], 'booked_phone': s[8],
        })
    rows_list = [{'row_label': k, 'seats': rows_dict[k]} for k in sorted(rows_dict.keys())]
    perf_info = {
        'performance_id': perf[0], 'performance_date': perf[1], 'show_name': perf[2],
        'show_time': str(perf[3]), 'date_display': f"{perf[1].strftime('%Y年%m月%d日')} {str(perf[3])[:5]}",
    }
    return render_template('booking.html', perf=perf_info, rows=rows_list)
# ========== 预订 API（直接 SQL，不使用存储过程） ==========
@app.route('/api/book', methods=['POST'])
def api_book():
    data = request.get_json()
    name = data.get('name', '').strip()
    phone = data.get('phone', '').strip()
    id_number = data.get('id_number', '').strip() or None
    email = data.get('email', '').strip() or None
    perf_id = data.get('performance_id')
    row_label = data.get('row_label', '').strip()
    seat_number = data.get('seat_number')

    if not name or not phone or not perf_id or not row_label or not seat_number:
        return jsonify({'success': False, 'message': '请填写完整的订票信息'})

    try:
        # 开启事务
        with db.session.begin_nested():  # 使用子事务，方便回滚
            # 1. 查询或创建观众（不加锁，因为观众信息独立）
            audience = db.session.execute(
                text("SELECT audience_id FROM audiences WHERE phone = :phone AND name = :name LIMIT 1"),
                {'phone': phone, 'name': name}
            ).fetchone()
            if audience:
                audience_id = audience[0]
                # 更新可选信息
                db.session.execute(
                    text("UPDATE audiences SET id_number = COALESCE(:idn, id_number), email = COALESCE(:em, email), updated_at = NOW() WHERE audience_id = :aid"),
                    {'idn': id_number, 'em': email, 'aid': audience_id}
                )
            else:
                result = db.session.execute(
                    text("INSERT INTO audiences (name, phone, id_number, email) VALUES (:name, :phone, :idn, :em)"),
                    {'name': name, 'phone': phone, 'idn': id_number, 'em': email}
                )
                audience_id = result.lastrowid

            # 2. 锁定座位行（FOR UPDATE）并检查状态
            seat = db.session.execute(
                text("SELECT seat_id, status, price FROM seats WHERE performance_id = :pid AND row_label = :row AND seat_number = :num FOR UPDATE"),
                {'pid': perf_id, 'row': row_label, 'num': seat_number}
            ).fetchone()
            if not seat:
                return jsonify({'success': False, 'message': f'座位 {row_label}{seat_number} 不存在'})
            seat_id, status, price = seat
            if status != '空闲':
                return jsonify({'success': False, 'message': f'座位 {row_label}{seat_number} 已被预订'})

            # 3. 更新座位状态
            db.session.execute(text("UPDATE seats SET status = '已订' WHERE seat_id = :sid"), {'sid': seat_id})

            # 4. 创建订票记录
            db.session.execute(
                text("INSERT INTO bookings (audience_id, performance_id, seat_id, status, booking_time) VALUES (:aid, :pid, :sid, '有效', NOW())"),
                {'aid': audience_id, 'pid': perf_id, 'sid': seat_id}
            )

        # 提交事务
        db.session.commit()
        return jsonify({'success': True, 'message': f'订票成功！座位：{row_label}{seat_number}，票价：{price}元'})

    except Exception as e:
        db.session.rollback()
        app.logger.error(f"订票异常: {str(e)}", exc_info=True)
        return jsonify({'success': False, 'message': f'订票失败：{str(e)}'})
# ========== 取消 API ==========
@app.route('/api/cancel', methods=['POST'])
def api_cancel():
    data = request.get_json()
    booking_id = data.get('booking_id')
    if not booking_id:
        return jsonify({'success': False, 'message': '请指定订票ID'})
    try:
        # 查询订票信息
        booking = db.session.execute(text("SELECT seat_id, status FROM bookings WHERE booking_id = :bid"), {'bid': booking_id}).fetchone()
        if not booking:
            return jsonify({'success': False, 'message': '订票记录不存在'})
        seat_id, status = booking
        if status != '有效':
            return jsonify({'success': False, 'message': f'该订票已{status}，无法取消'})

        # 更新订票状态
        db.session.execute(text("UPDATE bookings SET status = '已取消', cancel_time = NOW() WHERE booking_id = :bid"), {'bid': booking_id})
        # 释放座位
        db.session.execute(text("UPDATE seats SET status = '空闲' WHERE seat_id = :sid"), {'sid': seat_id})
        db.session.commit()
        return jsonify({'success': True, 'message': '取消成功'})
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': f'取消失败：{str(e)}'})

# ========== 改签 API ==========
@app.route('/api/change-seat', methods=['POST'])
def api_change_seat():
    data = request.get_json()
    booking_id = data.get('booking_id')
    new_row = data.get('new_row_label', '').strip()
    new_num = data.get('new_seat_number')

    if not booking_id or not new_row or not new_num:
        return jsonify({'success': False, 'message': '请提供完整的改签信息'})

    try:
        with db.session.begin_nested():
            # 1. 查询原订票并锁定
            booking = db.session.execute(
                text("SELECT seat_id, performance_id, audience_id, status FROM bookings WHERE booking_id = :bid FOR UPDATE"),
                {'bid': booking_id}
            ).fetchone()
            if not booking:
                return jsonify({'success': False, 'message': '订票记录不存在'})
            old_seat_id, perf_id, audience_id, status = booking
            if status != '有效':
                return jsonify({'success': False, 'message': f'当前订票状态为“{status}”，无法改签'})

            # 2. 【修复】演出时间检查（正确处理 TIME 类型）
            perf = db.session.execute(
                text("SELECT performance_date, show_time FROM performances WHERE performance_id = :pid"),
                {'pid': perf_id}
            ).fetchone()
            if perf:
                show_date = perf[0]
                show_time = perf[1]
                # 如果 show_time 是 timedelta，转换为 time
                if isinstance(show_time, timedelta):
                    from datetime import datetime
                    show_time = (datetime.min + show_time).time()
                show_datetime = datetime.combine(show_date, show_time)
                if datetime.now() > show_datetime:
                    return jsonify({'success': False, 'message': '演出已经开始，无法改签'})

            # 3. 锁定新座位并检查状态
            new_seat = db.session.execute(
                text("SELECT seat_id, status FROM seats WHERE performance_id = :pid AND row_label = :row AND seat_number = :num FOR UPDATE"),
                {'pid': perf_id, 'row': new_row, 'num': new_num}
            ).fetchone()
            if not new_seat:
                return jsonify({'success': False, 'message': f'新座位 {new_row}{new_num} 不存在'})
            new_seat_id, new_status = new_seat
            if new_status != '空闲':
                return jsonify({'success': False, 'message': f'新座位 {new_row}{new_num} 已被预订'})
            if new_seat_id == old_seat_id:
                return jsonify({'success': False, 'message': '新座位与原座位相同，无需改签'})

            # 4. 执行改签：释放原座位，锁定新座位，更新原订票的 seat_id
            db.session.execute(text("UPDATE seats SET status = '空闲' WHERE seat_id = :sid"), {'sid': old_seat_id})
            db.session.execute(text("UPDATE seats SET status = '已订' WHERE seat_id = :sid"), {'sid': new_seat_id})
            # 直接更新原订票记录，不新增
            db.session.execute(
                text("UPDATE bookings SET seat_id = :new_sid, notes = CONCAT(IFNULL(notes,''), ' 改签于 ', NOW(), ' 原座位改为 ', (SELECT CONCAT(row_label, seat_number) FROM seats WHERE seat_id = :old_sid)) WHERE booking_id = :bid"),
                {'new_sid': new_seat_id, 'old_sid': old_seat_id, 'bid': booking_id}
            )

        db.session.commit()
        return jsonify({'success': True, 'message': f'改签成功！新座位：{new_row}{new_num}'})

    except Exception as e:
        db.session.rollback()
        app.logger.error(f"改签异常: {str(e)}", exc_info=True)
        return jsonify({'success': False, 'message': f'改签失败：{str(e)}'})
# ========== 观众管理列表 ==========
@app.route('/audiences')
def audience_list():
    search = request.args.get('search', '').strip()
    if search:
        audiences = db.session.execute(text("""
            SELECT a.*, COUNT(CASE WHEN b.status = '有效' THEN 1 END) AS active_bookings
            FROM audiences a
            LEFT JOIN bookings b ON a.audience_id = b.audience_id
            WHERE a.name LIKE :kw OR a.phone LIKE :kw2
            GROUP BY a.audience_id ORDER BY a.updated_at DESC
        """), {'kw': f'%{search}%', 'kw2': f'%{search}%'}).fetchall()
    else:
        audiences = db.session.execute(text("""
            SELECT a.*, COUNT(CASE WHEN b.status = '有效' THEN 1 END) AS active_bookings
            FROM audiences a LEFT JOIN bookings b ON a.audience_id = b.audience_id
            GROUP BY a.audience_id ORDER BY a.updated_at DESC
        """)).fetchall()
    audience_list_data = []
    for a in audiences:
        audience_list_data.append({
            'audience_id': a[0], 'name': a[1], 'phone': a[2], 'id_number': a[3],
            'email': a[4], 'address': a[5], 'notes': a[6], 'created_at': a[7],
            'updated_at': a[8], 'active_bookings': a[9],
        })
    return render_template('audiences.html', audiences=audience_list_data, search=search)

# ========== 编辑观众页面 ==========
@app.route('/audience/<int:audience_id>/edit')
def audience_edit(audience_id):
    a = db.session.execute(text("SELECT * FROM audiences WHERE audience_id = :aid"), {'aid': audience_id}).fetchone()
    if not a:
        flash('观众不存在', 'error')
        return redirect(url_for('audience_list'))
    audience = {'audience_id': a[0], 'name': a[1], 'phone': a[2], 'id_number': a[3], 'email': a[4], 'address': a[5], 'notes': a[6]}
    bookings = db.session.execute(text("""
        SELECT b.booking_id, b.status, b.booking_time, b.cancel_time,
               p.performance_date, p.show_name, p.show_time,
               s.row_label, s.seat_number, s.seat_type, s.price
        FROM bookings b
        JOIN performances p ON b.performance_id = p.performance_id
        JOIN seats s ON b.seat_id = s.seat_id
        WHERE b.audience_id = :aid ORDER BY b.booking_time DESC
    """), {'aid': audience_id}).fetchall()
    booking_list = []
    for b in bookings:
        booking_list.append({
            'booking_id': b[0], 'status': b[1], 'booking_time': b[2], 'cancel_time': b[3],
            'performance_date': b[4], 'show_name': b[5], 'show_time': str(b[6]),
            'row_label': b[7], 'seat_number': b[8], 'seat_type': b[9], 'price': float(b[10]),
        })
    return render_template('audience_edit.html', audience=audience, bookings=booking_list)

# ========== 更新观众API ==========
@app.route('/api/audience/update', methods=['POST'])
def api_audience_update():
    data = request.get_json()
    audience_id = data.get('audience_id')
    name = data.get('name', '').strip()
    phone = data.get('phone', '').strip()
    id_number = data.get('id_number', '').strip() or None
    email = data.get('email', '').strip() or None
    address = data.get('address', '').strip() or None
    notes = data.get('notes', '').strip() or None
    if not name or not phone:
        return jsonify({'success': False, 'message': '姓名和电话不能为空'})
    try:
        db.session.execute(text("""
            UPDATE audiences SET name=:name, phone=:phone, id_number=:idn, email=:email,
            address=:addr, notes=:notes WHERE audience_id = :aid
        """), {'name': name, 'phone': phone, 'idn': id_number, 'email': email,
               'addr': address, 'notes': notes, 'aid': audience_id})
        db.session.commit()
        return jsonify({'success': True, 'message': '观众信息更新成功'})
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': f'更新失败：{str(e)}'})

# ========== 报表 ==========
@app.route('/report')
def report():
    init_performance_if_not_exists()
    today = date.today()
    stats = db.session.execute(text("""
        SELECT COUNT(DISTINCT p.performance_id) AS total_performances,
               SUM(CASE WHEN s.status = '已订' THEN 1 ELSE 0 END) AS total_booked,
               SUM(CASE WHEN s.status = '空闲' THEN 1 ELSE 0 END) AS total_free,
               COUNT(s.seat_id) AS total_seats,
               COALESCE(SUM(CASE WHEN s.status = '已订' THEN s.price ELSE 0 END), 0) AS total_revenue
        FROM performances p JOIN seats s ON p.performance_id = s.performance_id
        WHERE p.performance_date BETWEEN :today AND :day3
    """), {'today': today, 'day3': today + timedelta(days=2)}).fetchone()
    overall = {
        'total_performances': stats[0], 'total_booked': stats[1], 'total_free': stats[2],
        'total_seats': stats[3], 'total_revenue': float(stats[4]),
        'booking_rate': round(stats[1] / stats[3] * 100, 1) if stats[3] > 0 else 0,
    }
    daily_stats = []
    for i in range(3):
        d = today + timedelta(days=i)
        s = db.session.execute(text("""
            SELECT COUNT(s.seat_id) AS total,
                   SUM(CASE WHEN s.status = '已订' THEN 1 ELSE 0 END) AS booked,
                   SUM(CASE WHEN s.status = '空闲' THEN 1 ELSE 0 END) AS free,
                   COALESCE(SUM(CASE WHEN s.status = '已订' THEN s.price ELSE 0 END), 0) AS revenue,
                   SUM(CASE WHEN s.seat_type = '贵宾' AND s.status = '已订' THEN 1 ELSE 0 END) AS vip_booked,
                   SUM(CASE WHEN s.seat_type = '普通' AND s.status = '已订' THEN 1 ELSE 0 END) AS normal_booked
            FROM performances p JOIN seats s ON p.performance_id = s.performance_id
            WHERE p.performance_date = :d
        """), {'d': d}).fetchone()
        daily_stats.append({
            'date': d.strftime('%Y-%m-%d'), 'day_label': '今天' if i == 0 else ('明天' if i == 1 else '后天'),
            'total': s[0], 'booked': s[1], 'free': s[2], 'revenue': float(s[3]),
            'vip_booked': s[4], 'normal_booked': s[5], 'rate': round(s[1] / s[0] * 100, 1) if s[0] > 0 else 0,
        })
    recent = db.session.execute(text("""
        SELECT b.booking_id, b.status, b.booking_time, a.name, a.phone,
               p.performance_date, s.row_label, s.seat_number, s.price
        FROM bookings b JOIN audiences a ON b.audience_id = a.audience_id
        JOIN performances p ON b.performance_id = p.performance_id
        JOIN seats s ON b.seat_id = s.seat_id
        WHERE p.performance_date BETWEEN :today AND :day3
        ORDER BY b.booking_time DESC LIMIT 50
    """), {'today': today, 'day3': today + timedelta(days=2)}).fetchall()
    recent_bookings = []
    for r in recent:
        recent_bookings.append({
            'booking_id': r[0], 'status': r[1], 'booking_time': r[2], 'audience_name': r[3],
            'audience_phone': r[4], 'performance_date': r[5], 'row_label': r[6],
            'seat_number': r[7], 'price': float(r[8]),
        })
    end_date = today + timedelta(days=2)
    return render_template('report.html', overall=overall, daily_stats=daily_stats,
                           recent_bookings=recent_bookings, today=today, end_date=end_date)

# ========== 某场次订票列表 ==========
@app.route('/bookings/<int:perf_id>')
def booking_list(perf_id):
    perf = db.session.execute(text("SELECT performance_id, performance_date, show_name, show_time FROM performances WHERE performance_id = :pid"), {'pid': perf_id}).fetchone()
    if not perf:
        flash('场次不存在', 'error')
        return redirect(url_for('index'))
    perf_info = {
        'performance_id': perf[0],
        'performance_date': perf[1].strftime('%Y-%m-%d'),
        'show_name': perf[2],
        'show_time': str(perf[3])[:5],
    }
    
    # 统计数据
    # 统计数据
    stats = db.session.execute(text("""
        SELECT 
            COUNT(*) AS total,
            SUM(CASE WHEN b.status = '有效' THEN 1 ELSE 0 END) AS active,
            SUM(CASE WHEN b.status = '已取消' THEN 1 ELSE 0 END) AS cancelled,
            SUM(CASE WHEN b.status = '已改签' THEN 1 ELSE 0 END) AS changed,
            COALESCE(SUM(CASE WHEN b.status = '有效' THEN s.price ELSE 0 END), 0) AS revenue
        FROM bookings b
        JOIN seats s ON b.seat_id = s.seat_id
        WHERE b.performance_id = :pid
    """), {'pid': perf_id}).fetchone()    
    # 订票明细
    bookings = db.session.execute(text("""
        SELECT b.booking_id, b.status, b.booking_time, b.cancel_time, b.notes,
               a.audience_id, a.name, a.phone,
               s.row_label, s.seat_number, s.seat_type, s.price
        FROM bookings b
        JOIN audiences a ON b.audience_id = a.audience_id
        JOIN seats s ON b.seat_id = s.seat_id
        WHERE b.performance_id = :pid
        ORDER BY FIELD(b.status, '有效', '已改签', '已取消'), b.booking_time DESC
    """), {'pid': perf_id}).fetchall()
    
    booking_list_data = []
    for b in bookings:
        booking_list_data.append({
            'booking_id': b[0], 'status': b[1], 'booking_time': b[2], 'cancel_time': b[3],
            'notes': b[4], 'audience_id': b[5], 'audience_name': b[6], 'audience_phone': b[7],
            'row_label': b[8], 'seat_number': b[9], 'seat_type': b[10], 'price': float(b[11]),
        })
    
    return render_template('booking_list.html', perf=perf_info, bookings=booking_list_data,
                           stats={'total': stats[0], 'active': stats[1], 'cancelled': stats[2],
                                  'changed': stats[3], 'revenue': float(stats[4])})
# ========== 我的订票（按手机号查询） ==========
@app.route('/my_bookings', methods=['GET', 'POST'])
def my_bookings():
    bookings = []
    phone = ''
    if request.method == 'POST':
        phone = request.form.get('phone', '').strip()
        if phone:
            bookings = db.session.execute(text("""
                SELECT b.booking_id, b.status, b.booking_time, b.cancel_time,
                       p.performance_date, p.show_name, p.show_time,
                       s.row_label, s.seat_number, s.seat_type, s.price
                FROM bookings b
                JOIN performances p ON b.performance_id = p.performance_id
                JOIN seats s ON b.seat_id = s.seat_id
                JOIN audiences a ON b.audience_id = a.audience_id
                WHERE a.phone = :phone
                ORDER BY b.booking_time DESC
            """), {'phone': phone}).fetchall()
    return render_template('my_bookings.html', bookings=bookings, phone=phone)

# ========== 测试路由 ==========
@app.route('/test_db')
def test_db():
    try:
        db.session.execute(text("SELECT 1")).fetchone()
        return jsonify({"status": "ok", "message": "数据库连接成功"})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)})

if __name__ == '__main__':
    print("=" * 60)
    print("  剧场订票管理系统 v3.0 (完全重写版)")
    print("  启动地址: http://localhost:5000")
    print("=" * 60)
    app.run(debug=True, host='0.0.0.0', port=5000)