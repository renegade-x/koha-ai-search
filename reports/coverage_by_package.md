# Coverage per package (coverage.py report on the full-suite data, incl. real-model tests; 2026-12-11T22:16Z)

## rules
src\kohasearch\rules\privacy.py          39      0      8      1    98%   49->59
src\kohasearch\rules\sanitise.py         27      0      0      0   100%
src\kohasearch\rules\uncertainty.py      31      0     14      0   100%
src\kohasearch\rules\validation.py       62      5     28      5    89%   58, 79, 94, 98, 102
src\kohasearch\rules\visibility.py       60      0     24      0   100%
TOTAL                                   219      5     74      6    96%

1 empty file skipped.

## search
src\kohasearch\search\adapter.py         202      8     36      2    96%   142, 145-146, 185, 357-360
src\kohasearch\search\lexical.py          61      5     20      5    88%   42, 65, 78, 93, 111
src\kohasearch\search\models.py           39      0      0      0   100%
src\kohasearch\search\rank_fusion.py      41      0     14      0   100%
TOTAL                                    343     13     70      7    95%

1 empty file skipped.

## sidecar
src\kohasearch\sidecar\repositories.py     138     10      6      1    92%   75-79, 111-115, 197, 210-214
TOTAL                                      138     10      6      1    92%

1 empty file skipped.

## ai
src\kohasearch\ai\indexer.py                    92      3     16      2    95%   45, 142-143
src\kohasearch\ai\provider.py                   51      0     16      0   100%
src\kohasearch\ai\providers\__init__.py         21      1      8      1    93%   44
src\kohasearch\ai\providers\fake.py             67      3     28      3    94%   80, 84, 86
src\kohasearch\ai\providers\remote_stub.py      26      0      2      0   100%
src\kohasearch\ai\providers\sbert_alt.py         4      0      0      0   100%
src\kohasearch\ai\providers\sbert_local.py      45      4      8      1    91%   37->39, 40-41, 71-72
src\kohasearch\ai\registry.py                    9      1      0      0    89%   18
src\kohasearch\ai\vector_store.py               91      4      8      2    94%   84-85, 99, 149
TOTAL                                          406     16     86      9    95%

1 empty file skipped.
