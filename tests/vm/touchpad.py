"""A made-up touchpad, through the kernel's uinput: several fingers swipe across it. Runs in the test machine, as root.

usage: touchpad.py left|right|up|down [fingers]"""
import fcntl,os,struct,sys,time
way,n=sys.argv[1],int(sys.argv[2]) if len(sys.argv)>2 else 3
fd=os.open("/dev/uinput",os.O_WRONLY|os.O_NONBLOCK)
IOW=lambda nr,size:(1<<30)|(size<<16)|(ord("U")<<8)|nr
EV,KEY,ABS,PROP=IOW(100,4),IOW(101,4),IOW(103,4),IOW(110,4)
for e in (1,3): fcntl.ioctl(fd,EV,e)
for k in (0x110,0x14a,0x145,0x14d,0x14e,0x14f): fcntl.ioctl(fd,KEY,k)     # button, touch, finger, double, triple, quad
fcntl.ioctl(fd,PROP,0); fcntl.ioctl(fd,PROP,2)
W,H,RES=4000,2400,40
for code,hi,res in ((0,W,RES),(1,H,RES),(0x2f,4,0),(0x35,W,RES),(0x36,H,RES),(0x39,65535,0)):
    fcntl.ioctl(fd,ABS,code)
    fcntl.ioctl(fd,IOW(4,28),struct.pack("HHiiiiii",code,0,0,0,hi,0,0,res))
fcntl.ioctl(fd,IOW(3,92),struct.pack("HHHH80sI",3,0x1234,0x5678,1,b"Test Touchpad",0)); fcntl.ioctl(fd,(ord("U")<<8)|1)
time.sleep(2.5)
def ev(t,c,v): os.write(fd,struct.pack("llHHi",0,0,t,c,v))
def at(i,x,y,new=False):
    ev(3,0x2f,i)
    if new: ev(3,0x39,100+i)
    ev(3,0x35,int(x)); ev(3,0x36,int(y))
dx,dy={"left":(-1,0),"right":(1,0),"up":(0,-1),"down":(0,1)}[way]
x0,y0=2000-dx*900,1200-dy*800
for i in range(n): at(i,x0-500+i*500,y0,True)
ev(1,0x14a,1); ev(1,{2:0x14d,3:0x14e,4:0x14f}[n],1); ev(3,0,x0); ev(3,1,y0); ev(0,0,0); time.sleep(.05)
for s in range(1,41):
    for i in range(n): at(i,x0-500+i*500+dx*s*45,y0+dy*s*38)
    ev(0,0,0); time.sleep(.008)
for i in range(n): ev(3,0x2f,i); ev(3,0x39,-1)
ev(1,0x14a,0); ev(1,{2:0x14d,3:0x14e,4:0x14f}[n],0); ev(0,0,0); time.sleep(1.2)
