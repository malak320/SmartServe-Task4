import os, tempfile, unittest
from datetime import timedelta
# Isolate tests from the real demo database.
_tmp=tempfile.TemporaryDirectory(); os.environ['DB_PATH']=_tmp.name+'/test.db'
from database import init, connect, today
from tools import Tools, declarations, staff_update_order_status

class ToolTests(unittest.TestCase):
    def setUp(self):
        with connect() as c:
            for name in ['notifications','handoffs','tickets','appointments','orders','customers','services','slots','meta']:
                c.execute(f'DELETE FROM {name}') if c.execute('SELECT 1 FROM sqlite_master WHERE name=?',(name,)).fetchone() else None
        init(); self.t=Tools(1)
    def day(self):
        d=today()+timedelta(days=1)
        while d.weekday()==5: d+=timedelta(days=1)
        return str(d)
    def test_seed(self):
        with connect() as c:
            for table,n in [('customers',10),('services',5),('orders',15)]: self.assertEqual(c.execute('SELECT COUNT(*) FROM '+table).fetchone()[0],n)
            self.assertGreaterEqual(c.execute('SELECT COUNT(DISTINCT day) FROM slots').fetchone()[0],7)
        self.assertEqual(len(declarations()),17)
    def test_prices_and_unknown(self):
        self.assertEqual(self.t.get_services('موبايل')['services'][0]['price'],500)
        self.assertFalse(self.t.get_services('تنظيف سيارات')['ok'])
    def test_identity(self):
        self.assertTrue(self.t.search_customer(phone='0791234567')['ok'])
        self.assertFalse(Tools(2).search_customer(phone='0791234567')['ok'])
        self.assertFalse(Tools(2).get_order_status(1024)['ok'])
        self.assertTrue(self.t.get_order_status(1024)['ok'])
        self.assertFalse(self.t.update_customer(2,name='wrong')['ok'])
    def test_book_confirm_and_collision(self):
        args=dict(customer_id=1,service_id='consultation',datetime=self.day()+'T12:00')
        self.assertTrue(self.t.book_appointment(**args)['confirmation_required'])
        with connect() as c: self.assertEqual(c.execute('SELECT COUNT(*) FROM appointments').fetchone()[0],1)
        self.t.approve(); r=self.t.book_appointment(**args); self.assertTrue(r['ok']); self.assertTrue(r['notification']['ok'])
        self.assertFalse(self.t.book_appointment(**args)['ok'])
    def test_approval_exact(self):
        args=dict(customer_id=1,service_id='consultation',datetime=self.day()+'T12:00')
        self.t.book_appointment(**args); self.t.approve()
        changed=dict(args,datetime=self.day()+'T15:00')
        self.assertTrue(self.t.book_appointment(**changed)['confirmation_required']); self.t.deny()
        with connect() as c: self.assertEqual(c.execute('SELECT COUNT(*) FROM appointments').fetchone()[0],1)
    def test_cancel_and_reschedule(self):
        self.assertFalse(Tools(2).cancel_appointment(1)['ok'])
        self.assertTrue(self.t.reschedule_appointment(1,self.day()+'T15:00')['confirmation_required'])
        self.t.approve(); self.assertTrue(self.t.reschedule_appointment(1,self.day()+'T15:00')['ok'])
        self.assertTrue(self.t.cancel_appointment(1)['confirmation_required']); self.t.deny()
        self.assertEqual(self.t.get_my_appointments()['appointments'][0]['status'],'booked')
        self.t.cancel_appointment(1); self.t.approve(); self.assertTrue(self.t.cancel_appointment(1)['ok'])
    def test_saturday(self):
        d=today()+timedelta(days=1)
        while d.weekday()!=5:d+=timedelta(days=1)
        r=self.t.get_available_slots('consultation',str(d)); self.assertEqual(r['slots'],[]); self.assertTrue(r['alternatives'])
    def test_support_and_staff(self):
        self.assertTrue(self.t.create_ticket(1,'الخدمة سيئة')['ok'])
        self.assertTrue(self.t.handoff_to_human(1,'طلب موظف')['ok'])
        self.assertFalse(self.t.update_order_status(1024,'Completed')['ok'])
        self.assertTrue(staff_update_order_status(1024,'Completed',is_staff=True)['ok'])
        self.assertEqual(self.t.get_order_status(1024)['order']['status'],'Completed')
    def test_create_and_notification(self):
        g=Tools(); r=g.create_customer('Test','0799999999','new@example.com'); self.assertTrue(r['ok'])
        self.assertTrue(g.update_customer(r['customer_id'],name='New name')['ok'])
        self.assertTrue(g.send_notification(r['customer_id'],'test')['ok'])
        self.assertTrue(self.t.send_reminder(1)['ok'])

if __name__=='__main__': unittest.main(verbosity=2)
