"""Six-module synthetic checkout fixture, independent tests and dependency metadata."""
SOURCES = ['subtotal.py','discount.py','net.py','tax.py','shipping.py','checkout.py']
DEPENDENCIES = {'net.py': {'subtotal','discount'}, 'checkout.py': {'net','tax','shipping'}}
SIGNATURES = {
 'subtotal.py': ('subtotal',['price','quantity'],[]),
 'discount.py': ('discount',['amount','percent'],[]),
 'net.py': ('net',['price','quantity','percent'],[]),
 'tax.py': ('tax',['amount','rate'],[]),
 'shipping.py': ('shipping',['amount','express'],[False]),
 'checkout.py': ('checkout',['price','quantity','percent','rate','express'],[False]),
}
RULES = {
 'subtotal.py':'subtotal(price, quantity): require both exact nonnegative int (type(x) is int; reject bool and subclasses) or ValueError. Return price*quantity.',
 'discount.py':'discount(amount, percent): require amount exact nonnegative int and percent exact int 0..100 or ValueError. Use type(x) is int. Return amount*percent//100 (floor discount cents).',
 'net.py':'net(price, quantity, percent): use subtotal(price, quantity), then discount(amount, percent); return amount minus discount. Reuse both imported helpers for validation. Preserve imports.',
 'tax.py':'tax(amount, rate): exact nonnegative int amount and exact int rate 0..100 or ValueError. Use type(x) is int. Return amount*rate//100.',
 'shipping.py':'shipping(amount, express=False): exact nonnegative int amount and exact bool express or ValueError. Shipping is 500 if amount < 5000 else 0, plus 900 if express. Use type checks.',
 'checkout.py':'checkout(price, quantity, percent, rate, express=False): call net(price, quantity, percent), then tax and shipping on that net amount. Preserve imports, signature and return exactly net, tax, shipping, total keys; total is net+tax+shipping. All integer cents.',
}
FILES = {}
for name in SOURCES:
    fn,args,defaults=SIGNATURES[name]
    arglist=', '.join(args[:-1]+[args[-1]+'=False']) if defaults else ', '.join(args)
    imports=''.join('from '+h+' import '+h+'\n' for h in sorted(DEPENDENCIES.get(name,set())))
    FILES[name]=imports+'\ndef '+fn+'('+arglist+'):\n    return '+('{"net": 0, "tax": 0, "shipping": 0, "total": 0}' if fn=='checkout' else '0')+'\n'

# Handwritten independent expected values, including invalid type and large-integer cases.
CASES = {
'subtotal': [
 ('normal','subtotal(12, 3)',36),('zero','subtotal(100, 0)',0),('huge','subtotal(10**34, 3)',3*10**34),
 ('invalid','subtotal(True, 2)',None),('negative','subtotal(2,-1)',None),('subclass','subtotal(DerivedInt(3),2)',None)],
'discount': [
 ('normal','discount(501, 17)',85),('zero','discount(501, 0)',0),('full','discount(501,100)',501),
 ('huge','discount(10**34+9, 37)',(10**34+9)*37//100),('invalid','discount(100, True)',None),
 ('range','discount(100,101)',None),('subclass','discount(100,DerivedInt(3))',None)],
'net': [
 ('normal','net(501, 3,17)',1248),('zero','net(1,0,50)',0),('full','net(1,100,100)',0),
 ('huge','net(10**34+9,3,37)',(10**34+9)*3-(10**34+9)*3*37//100),
 ('invalid','net(True,1,0)',None),('rate','net(1,1,-1)',None)],
'tax': [
 ('normal','tax(501,17)',85),('zero','tax(100,0)',0),('huge','tax(10**34+9,37)',(10**34+9)*37//100),
 ('invalid','tax(100,True)',None),('range','tax(100,-1)',None),('subclass','tax(DerivedInt(3),5)',None)],
'shipping': [
 ('regular','shipping(4999)',500),('threshold','shipping(5000)',0),('express','shipping(5000,True)',900),
 ('express_low','shipping(4999,True)',1400),('bad_flag','shipping(100,1)',None),('subclass','shipping(DerivedInt(3))',None)],
'checkout': [
 ('normal','checkout(501,3,17,20)',{'net':1248,'tax':249,'shipping':500,'total':1997}),
 ('discount_threshold','checkout(5000,1,1,10)',{'net':4950,'tax':495,'shipping':500,'total':5945}),
 ('threshold','checkout(5000,1,0,0,True)',{'net':5000,'tax':0,'shipping':900,'total':5900}),
 ('zero','checkout(100,0,0,0)',{'net':0,'tax':0,'shipping':500,'total':500}),
 ('bad_rate','checkout(100,1,0,101)',None),('bad_qty','checkout(100,-1,0,0)',None),
 ('bad_flag','checkout(100,1,0,0,1)',None)]
}
TEST_COUNTS={n+'.py':len(c) for n,c in CASES.items()}
TESTS=['test_'+n for n in SOURCES]
for fn,cases in CASES.items():
    text=f'import unittest\nfrom {fn} import {fn}\nclass DerivedInt(int):\n    pass\nclass Checks(unittest.TestCase):\n'
    for ident,expr,value in cases:
        text+=f'    def test_{ident}(self):\n'
        if value is None:
            text+=f'        with self.assertRaises(ValueError):\n            {expr}\n'
        else:
            text+=f'        self.assertEqual({expr}, {value!r})\n'
    FILES['test_'+fn+'.py']=text
TOTAL=sum(TEST_COUNTS.values())
HIDDEN = '''import unittest
import random
from subtotal import subtotal
from discount import discount
from net import net
from tax import tax
from shipping import shipping
from checkout import checkout
class IndependentCases(unittest.TestCase):
    def test_randomized_pipeline(self):
        rng=random.Random(42917)
        inputs=[(4999,1,0,20,False),(5000,1,0,20,False),(5001,1,0,20,False),(5001,1,0,20,True)]
        for i in range(600):
            p=rng.choice([0,1,4999,5000,5001,10**34+7,rng.randrange(12000)])
            q=rng.choice([0,1,2,3,10**10])
            d,r=rng.randrange(101),rng.randrange(101)
            e=bool(rng.randrange(2))
            inputs.append((p,q,d,r,e))
        for i,(p,q,d,r,e) in enumerate(inputs):
            a=p*q
            cut=a*d//100
            n=a-cut
            t=n*r//100
            s=(500 if n<5000 else 0)+(900 if e else 0)
            with self.subTest(i=i):
                self.assertEqual(subtotal(p,q),a)
                self.assertEqual(discount(a,d),cut)
                self.assertEqual(net(p,q,d),n)
                self.assertEqual(tax(n,r),t)
                self.assertEqual(shipping(n,e),s)
                out=checkout(p,q,d,r,e)
                self.assertEqual(out,{"net":n,"tax":t,"shipping":s,"total":n+t+s})
                self.assertTrue(all(type(v) is int for v in out.values()))
'''
PLAN={'sources':SOURCES,'tests':TESTS,'support':[],'final_min_tests':TOTAL,'max_repairs':1,'tasks':[]}
for name in SOURCES:
    ident=name[:-3]
    deps=sorted(DEPENDENCIES.get(name,set()))
    PLAN['tasks'].append({'id':ident,'depends_on':deps,'edits':[name],'reads':[h+'.py' for h in deps],
        'tests':['test_'+name],'min_tests':TEST_COUNTS[name],'task':RULES[name]+' Use integer arithmetic, no additional imports or effects.'})
