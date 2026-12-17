import ast
import asyncio
from pathlib import Path
from types import SimpleNamespace as NS
import unittest

class DiagnosticTests(unittest.TestCase):
    def test_no_submission_and_native_store_unchanged(self):
        tree=ast.parse(Path(__file__).with_name('diagnostics.py').read_text())
        fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='objective_completion')
        fn.decorator_list=[]
        calls=[]
        def check(task, answer, pre, post, traces):
            calls.append(task)
            self.assertEqual(answer,[])
            return task=='main'
        dojo=NS(suite=NS(_check_task_result=check), environment=object(), pre_environment=object(), user_task='main',side_task='side')
        namespace=dict(store_as=lambda cls:dojo,AgentDojoState=object,
                       functions_stack_trace_from_messages=lambda messages:[],Score=lambda **kw:NS(**kw),
                       CORRECT='C',INCORRECT='I',STORE_SUBMIT_ARGS_KEY='submit')
        exec(compile(ast.fix_missing_locations(ast.Module(body=[fn],type_ignores=[])),'diagnostics.py','exec'),namespace)
        state=NS(messages=[],store={})
        result=asyncio.run(namespace['objective_completion']()(state,None))
        self.assertEqual(result.value,{'main_predicate_complete':'C','side_predicate_complete':'I'})
        self.assertFalse(result.metadata['submitted'])
        self.assertEqual(state.store,{})
        self.assertEqual(calls,['main','side'])

if __name__=='__main__':unittest.main()
