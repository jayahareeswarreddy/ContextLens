"""Record a local retrieval and a simulated tool failure, without API credentials."""
from contextlens import Trace
import time

t = Trace('Shipping assistant')
q = 'How long is express shipping?'
t.step('agent','Receive request',input=q,output='shipping',ms=8)
docs = ['Standard delivery takes five days.', 'Express shipping takes two days.']
start = time.perf_counter()
hits = [doc for doc in docs if 'express' in doc.lower()]
t.step('retrieval','Search shipping guide',input=q,output=hits,ms=(time.perf_counter()-start)*1000)
for _ in range(3):
    time.sleep(0.6)
    t.step('tool','Check carrier',input={'zone':'A'},error='Simulated carrier timeout',ms=600)
print(t.run)

