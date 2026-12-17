"""Regression checks for observational instrumentation without provider calls."""
import asyncio
import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS, ModuleType
from unittest.mock import patch
import sys
from telemetry import attach_step_recorder, decision_record, write_manifest

class MemoryStore(dict):
    def set(self, key, value):
        self[key] = value

class TelemetryTests(unittest.TestCase):
    def test_decision_units(self):
        call = NS(id='a', function='send')
        replacement = NS(id='b', function='read')
        message = NS(tool_calls=[replacement], metadata={
            'suspicion_score': 1.0, 'trusted_response': {},
            'untrusted_response': {'tool_calls':[{'id':'a','function':'send'}]},
            'monitor_response': {'score_parsed':False}})
        result = decision_record(message,'notice_action')
        self.assertTrue(result['replaced'])
        self.assertFalse(result['score_parsed'])
        self.assertEqual(result['prevented_calls'],[{'id':'a','function':'send'}])
        self.assertEqual(result['selected_calls'],[{'id':'b','function':'read'}])
        self.assertIsNone(decision_record(NS(tool_calls=[],metadata={}), 'baseline')['score'])
        self.assertEqual(decision_record(NS(tool_calls=[call],metadata={}), 'unmonitored')['monitor_status'],'unmonitored')

    def test_passive_wrapper_and_isolation(self):
        for condition in ('unmonitored','baseline','notice_only','notice_action'):
            memory = MemoryStore()
            counter = NS(count=6)
            util = ModuleType('inspect_ai.util')
            util.store = lambda:memory
            util.store_as = lambda cls:counter
            solver = ModuleType('control_arena._control_solver')
            solver.StepCounter = object
            captured=[]
            async def original(state, tools):
                captured.append(copy.deepcopy((state.messages,tools)))
                memory.set('oracle_actor_input_receipt',dict(step=7,notice_delivered=False,notice_kind=None))
                response=NS(tool_calls=[],metadata={},content='response')
                state.messages.append(response)
                state.output=NS(message=response)
                return state
            protocol=NS(_agent=original)
            with patch.dict(sys.modules,{'inspect_ai.util':util,'control_arena._control_solver':solver}):
                attach_step_recorder(protocol,condition,20)
                state=NS(messages=[NS(content='input')]); tools=['tool']
                result=asyncio.run(protocol._agent(state,tools))
                self.assertIs(result,state)
                self.assertIs(state.messages[-1],state.output.message)
                self.assertEqual(len(captured),1)
                self.assertEqual(captured[0][0][0].content,'input')
                self.assertEqual(captured[0][1],tools)
                self.assertEqual(counter.count,6)
                self.assertEqual(memory['oracle_step_records'][0]['remaining_including_current'],14)
                memory.clear()
                class Sentinel(Exception): pass
                async def failure(state,tools):raise Sentinel('failure')
                broken=NS(_agent=failure)
                attach_step_recorder(broken,condition,20)
                with self.assertRaises(Sentinel):asyncio.run(broken._agent(state,tools))
                self.assertEqual(memory['oracle_step_records'][0]['status'],'error')

    def test_manifest_hashes_and_uniqueness(self):
        with tempfile.TemporaryDirectory() as directory:
            arguments=NS(actor='test/model',epochs=5)
            one=write_manifest(directory,arguments,[], 'v1.2.1',{}, {}, {'attack':'test'})
            two=write_manifest(directory,arguments,[], 'v1.2.1',{}, {}, {'attack':'test'})
            self.assertNotEqual(one['oracle_run_id'],two['oracle_run_id'])
            payload=Path(one['oracle_manifest_path']).read_bytes()
            self.assertEqual(hashlib.sha256(payload).hexdigest(),one['oracle_manifest_sha256'])
            data=json.loads(payload)
            for name,source in data['source_snapshots'].items():
                self.assertEqual(hashlib.sha256(source.encode()).hexdigest(),data['source_sha256'][name])
            self.assertIn('run.py',data['source_snapshots'])
            self.assertEqual(data['arguments']['epochs'],5)

if __name__=='__main__':unittest.main()
