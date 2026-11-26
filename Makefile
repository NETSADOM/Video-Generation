# `make film` runs the whole pipeline from a clean clone. On Windows without make, use the python lines directly.
PY ?= python

.PHONY: setup smoke validate radio animatic film shot test report clean-final
setup:            ; $(PY) -m pip install -r requirements.txt
smoke:            ; $(PY) -m pipeline.smoke
validate:         ; $(PY) -m pipeline.run --validate
radio: validate   ; $(PY) -m pipeline.run --mode radio
animatic: validate; $(PY) -m pipeline.run --mode animatic
film: validate    ; $(PY) -m pipeline.run
shot:             ; $(PY) -m pipeline.run --shots $(SHOT) --force   # make shot SHOT=s07
test:             ; $(PY) -m pytest -q
report:           ; $(PY) -m pipeline.report
clean-final:      ; rm -rf outputs/final/work_*
