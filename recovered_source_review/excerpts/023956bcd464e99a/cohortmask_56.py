def cohortmask(s,c):
    return s.map(norm).map(lambda x: ('mimic' in x) if c=='MIMIC' else ('eicu' in x))
