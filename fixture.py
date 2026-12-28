"""Deterministic synthetic geometry near Providence or Wilmington. No downloads."""
from standard import closing,sqlite3,struct


def fixture(path,other=False):
    path.touch(exist_ok=False)
    with closing(sqlite3.connect(path)) as db:
        db.executescript('''
            CREATE TABLE feat(id INTEGER PRIMARY KEY,layer TEXT,cls TEXT,name TEXT,minz INTEGER,geom BLOB);
            CREATE VIRTUAL TABLE feat_idx USING rtree(id,minx,maxx,miny,maxy,minz,maxz);
            CREATE TABLE poi(id INTEGER PRIMARY KEY,cls TEXT,name TEXT,lon REAL,lat REAL);
            CREATE TABLE meta(key TEXT PRIMARY KEY,value TEXT);
        ''')
        lon,lat = (-75550000,39740000) if other else (-71413000,41824000)
        db.execute("INSERT INTO poi VALUES (1,'clinic','Test clinic',?,?)",(lon/1e6,lat/1e6))
        db.execute("INSERT INTO meta VALUES ('fixture','synthetic')")
        for i in range(1,386 if other else 4099):
            x = lon+((i*439)%171-85)*431
            y = lat+((i*97)%109-54)*591
            zoom = (5,6,7,8,9,10,12,14,15,16)[i%10]
            if i%7==0:
                kind,cls = 'place','town'
                data = [1,1,x,y]
                dx=dy=0
            elif i%3==0:
                kind,cls = 'land','park'
                dx,dy = 112+i%11,240
                data = [1,5,x,y,dx,0,0,dy,-dx,0,0,-dy]
            else:
                kind,cls = 'road','minor'
                dx,dy = 312,140+i%7
                data = [1,3,x,y,111,70,201,dy-70]
            name = None if i%5==1 else ('École 北 '+str(i%32) if i%5==2 else 'Trial Road')
            db.execute('INSERT INTO feat VALUES (?,?,?,?,?,?)',
                       (i,kind,cls,name,zoom,struct.pack('<%di'%len(data),*data)))
            db.execute('INSERT INTO feat_idx VALUES (?,?,?,?,?,?,?)',
                       (i,x/1e6,(x+dx)/1e6,y/1e6,(y+dy)/1e6,zoom,30))
        db.commit()
