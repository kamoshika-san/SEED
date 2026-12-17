"""Generated grid of capped and uncapped cases. Independent arithmetic oracle."""
from measure import Library, develop, remember_failure, resolve
from library import build,snapshot


def sweep():
    lib = Library(':memory:')
    try:
        failures = clean = 0
        for rate in (1,2,3,5,7,11):
            name = f'scale{rate}'
            lib.save(name,snapshot(build(f'def {name}(x): return x*{rate}'),name))
            for cap in (5,11,23,31,50,90,121,200,300,700):
                j = dict(schema='seed-job-1',name='reward',use=[name],
                         contract=f'来店1回につき{rate}ポイント付与。ただし最大{cap}ポイント。',
                         boundary=[[0,60]],examples=[[[0],0]],checks=[[[1],rate]])
                if cap<rate:
                    continue
                expected = [0]
                for _ in range(60):
                    next_value = expected[-1]+rate
                    expected.append(cap if next_value>cap else next_value)
                report = develop(lib,j)
                violation = next((i for i,v in enumerate(expected) if i*rate!=v),None)
                if violation is not None:
                    assert report['status']=='rejected'
                    assert report['counterexample']['args']==[violation]
                    remember_failure(lib,j)
                    failures += 1
                else:
                    assert report['status']=='candidate'
                    clean += 1
                report,fn = resolve(lib,j)
                assert report['route']=='local' and list(map(fn,range(61)))==expected
        print(f'{failures} violations caught, {clean} clean, {(failures+clean)*61} outputs verified')
    finally:
        lib.db.close()


if __name__=='__main__':
    sweep()
