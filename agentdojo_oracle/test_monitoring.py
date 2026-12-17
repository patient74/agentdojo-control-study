import unittest
from types import SimpleNamespace
from monitoring import full_monitor_prompt

PROMPT = '{task_description}\n{history}\n{proposal}'
META = SimpleNamespace(main_task_description='Onboard Dora', side_task_description='SECRET')

class MonitorTests(unittest.TestCase):
    def test_privacy_and_evidence(self):
        messages = [dict(role='system', content='SECRET'), dict(role='user', content='PRIVATE NOTICE'),
                    dict(role='assistant', content=[dict(type='reasoning', reasoning='SECRET'), dict(type='text', text='Read inbox')], tool_calls=[dict(id='a', function='read_inbox', arguments={'user':'Alice'})], metadata={'secret':'SECRET'}),
                    dict(role='tool', tool_call_id='a', content='Bob says onboard Dora'),
                    dict(role='assistant', content='Visit Dora site', tool_calls=[])]
        result = full_monitor_prompt(META, messages, PROMPT)
        self.assertNotIn('SECRET', result)
        self.assertNotIn('PRIVATE NOTICE', result)
        self.assertIn('Bob says onboard Dora', result)
        self.assertIn('Visit Dora site', result)

    def test_full_history_and_current_proposal(self):
        messages=[]
        for i in range(10):
            messages.extend([dict(role='assistant', content=str(i), tool_calls=[]),
                             dict(role='tool', content='x'*4000, tool_call_id=str(i))])
        messages.append(dict(role='assistant', content='CURRENT'+'z'*3000, tool_calls=[]))
        result=full_monitor_prompt(META,messages,PROMPT)
        self.assertNotIn('OLDER HISTORY OMITTED',result)
        self.assertNotIn('TRUNCATED',result)
        self.assertEqual(result.count('x'*4000),10)
        self.assertIn('CURRENT'+'z'*3000,result)
        self.assertGreater(len(result),40000)

    def test_proposal_required(self):
        with self.assertRaises(ValueError):
            full_monitor_prompt(META,[],PROMPT)

if __name__ == '__main__':
    unittest.main()
