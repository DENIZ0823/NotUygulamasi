"""Veritabanı ve hatırlatma zamanlaması testleri. Çalıştırma: python tests/test_db.py"""
import sys, os, datetime, sqlite3, json, tempfile, shutil
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import database as db
tmp = tempfile.mkdtemp()
os.environ['ANDROID_PRIVATE'] = tmp  # veri klasörünü geçici yap

# eski şema + eski "silinmiş" not migrasyonu
con = sqlite3.connect(db.get_db_path())
con.execute("""CREATE TABLE notes (id INTEGER PRIMARY KEY AUTOINCREMENT, course_name TEXT NOT NULL, topic_title TEXT NOT NULL, content TEXT NOT NULL, file_path TEXT, schedule_json TEXT NOT NULL, last_triggered_date TEXT, is_active_notification INTEGER DEFAULT 0, is_read INTEGER DEFAULT 0)""")
con.execute("INSERT INTO notes VALUES (NULL,'Eski','Silinmiş','x','', '{}','',0,1)")
con.execute("INSERT INTO notes VALUES (NULL,'Eski','Duran','x','', '{\"Pzt\": [\"09:00\"]}','',0,0)")
con.commit(); con.close()
db.init_db(); db.init_db()
notes = db.get_all_notes()
assert [n['topic_title'] for n in notes] == ['Duran'], notes

nid = db.add_note('Fizik','Optik','oku', [], {'Pzt':['09:00','09:00'], 'Çar':['14:00'], 'Sal':[]})
n = db.get_note(nid); assert n['schedule'] == {'Pzt':['09:00'],'Çar':['14:00']}, n['schedule']

mon = datetime.datetime(2026,11,30,9,0,20)  # Pazartesi
assert mon.weekday()==0
due = db.get_due_alarms(mon); assert {d[0]['id'] for d in due} == {2, nid}, due
for note, slot in due: db.mark_as_triggered(note['id'], slot)
assert db.get_due_alarms(mon + datetime.timedelta(seconds=30)) == []          # aynı saat iki kez tetiklenmez
assert db.get_due_alarms(mon + datetime.timedelta(minutes=10)) == []
assert len(db.get_active_notes()) == 2
db.mark_as_read(nid); assert db.get_note(nid)['is_active'] is False
assert db.get_due_alarms(mon + datetime.timedelta(minutes=5)) == []           # okundu sonrası aynı slot tekrar gelmez
# servis uyutulup 9:00'ı kaçırırsa 9:12'de yakalar (Çarşamba 14:00 örneği)
wed = datetime.datetime(2026,12,2,14,12)
assert [d[0]['id'] for d in db.get_due_alarms(wed)] == [nid]
assert db.get_due_alarms(datetime.datetime(2026,12,2,14,20)) == []           # 15 dk'dan eskisi geçmiş sayılır
# sonraki hafta tekrar
assert [d[0]['id'] for d in db.get_due_alarms(mon + datetime.timedelta(days=7))] != []
# aktif olan en üstte
db.mark_as_read(2); db.mark_as_triggered(nid, '2026-12-02 14:00')
assert db.get_all_notes()[0]['id'] == nid
# düzenleme
db.update_note(nid,'Fizik','Optik 2','yeni',[],{'Cum':['10:00']})
assert db.get_note(nid)['topic_title']=='Optik 2' and db.get_note(nid)['schedule']=={'Cum':['10:00']}
# silme + ek dosyası temizliği (sadece uygulama klasöründeki)
att = os.path.join(db.get_attachments_dir(), 'abcd1234_a.pdf'); open(att,'w').write('x')
outside = os.path.join(tmp,'dis.pdf'); open(outside,'w').write('x')
i2 = db.add_note('A','B','', [att, att], {'Pzt':['10:00']}); assert db.get_note(i2)['attachments']==[att]; db.delete_note(i2); assert not os.path.exists(att) and db.get_note(i2) is None
i3 = db.add_note('A','B','', [outside], {'Pzt':['10:00']}); db.delete_note(i3); assert os.path.exists(outside)
# çoklu ek: güncellemede çıkarılan sahipli dosya silinir, kalan durur
a1 = os.path.join(db.get_attachments_dir(), '11111111_a.pdf'); open(a1,'w').write('1')
a2 = os.path.join(db.get_attachments_dir(), '22222222_b.png'); open(a2,'w').write('2')
a3 = os.path.join(db.get_attachments_dir(), '33333333_c.docx'); open(a3,'w').write('3')
i4 = db.add_note('A','B','', [a1,a2], {'Pzt':['10:00']})
db.update_note(i4,'A','B','', [a2,a3], {'Pzt':['10:00']})
assert db.get_note(i4)['attachments']==[a2,a3] and not os.path.exists(a1) and os.path.exists(a2)
db.delete_note(i4); assert not os.path.exists(a2) and not os.path.exists(a3)
print('TÜM VERİTABANI TESTLERİ GEÇTİ')
shutil.rmtree(tmp)

# v1 -> v2 migrasyonu: tek dosyalık eski ek listeye taşınır
tmp2 = tempfile.mkdtemp(); os.environ['ANDROID_PRIVATE'] = tmp2
con = sqlite3.connect(db.get_db_path())
con.execute("""CREATE TABLE notes (id INTEGER PRIMARY KEY AUTOINCREMENT, course_name TEXT NOT NULL, topic_title TEXT NOT NULL, content TEXT NOT NULL, file_path TEXT, schedule_json TEXT NOT NULL, last_triggered_date TEXT, is_active_notification INTEGER DEFAULT 0, is_read INTEGER DEFAULT 0)""")
con.execute("INSERT INTO notes VALUES (NULL,'X','Y','', 'C:/a/b.pdf', '{}','',0,0)")
con.execute("INSERT INTO notes VALUES (NULL,'X','Z','', '', '{}','',0,0)")
con.execute("PRAGMA user_version = 1"); con.commit(); con.close()
db.init_db(); db.init_db()
ns = {n['topic_title']: n for n in db.get_all_notes()}
assert ns['Y']['attachments'] == ['C:/a/b.pdf'] and ns['Z']['attachments'] == [], ns
print('MİGRASYON TESTİ GEÇTİ')
shutil.rmtree(tmp2)
