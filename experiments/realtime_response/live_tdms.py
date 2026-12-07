"""Read complete segments from a growing TDMS voltage file without owning the DAQ."""
from contextlib import contextmanager
from io import BytesIO
import math
import os
import struct
from time import monotonic, sleep

import numpy as np
from nptdms import __version__ as NPTDMS_VERSION
from nptdms.common import ObjectPath, toc_properties as TOC
from nptdms.tdms_segment import TdmsSegment
from nptdms.types import DoubleFloat


LEAD=struct.Struct("<4sIIQQ")
OPEN_SEGMENT=(1<<64)-1
SUPPORTED_TOC=sum(TOC[key] for key in ("kTocMetaData","kTocNewObjList","kTocRawData","kTocInterleavedData"))
HEADER_WRITE_GRACE_S=3.


class InvalidLead(ValueError):
    pass


@contextmanager
def shared_read(path):
    """Windows: request read access and explicitly permit concurrent read/write/delete."""
    if os.name!="nt":
        with open(path,"rb",buffering=0) as f:
            yield f
        return
    import ctypes
    from ctypes import wintypes
    import msvcrt

    kernel=ctypes.WinDLL("kernel32",use_last_error=True)
    create=kernel.CreateFileW
    create.argtypes=[wintypes.LPCWSTR,wintypes.DWORD,wintypes.DWORD,ctypes.c_void_p,
                     wintypes.DWORD,wintypes.DWORD,wintypes.HANDLE]
    create.restype=wintypes.HANDLE
    handle=create(str(path),0x80000000,7,None,3,0x80,None)
    if handle==ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        fd=msvcrt.open_osfhandle(handle,os.O_RDONLY|os.O_BINARY)
    except OSError:
        kernel.CloseHandle(ctypes.c_void_p(handle))
        raise
    with os.fdopen(fd,"rb",buffering=0) as f:
        yield f


class IncrementalSegments:
    def __init__(self,file,fs):
        if NPTDMS_VERSION!="1.10.0":
            raise ValueError("Live TDMS currently requires npTDMS==1.10.0; offline replay is unaffected")
        self.f,self.fs=file,fs
        self.offset=0
        self.previous=None
        self.objects={}
        self.properties={}
        self.paths=None
        self.identity=None
        self.start_utc=None
        self.reason="header"
        self.samples=0
        self.pending_lead=None

    def lead(self,at):
        self.f.seek(at)
        header=self.f.read(LEAD.size)
        if len(header)!=LEAD.size:
            return None
        tag,mask,version,size,meta=LEAD.unpack(header)
        if tag!=b"TDSm" or version not in (4712,4713) or mask&~SUPPORTED_TOC:
            raise InvalidLead(f"TDMS 段头无法读取（字节 {at}，标记 {tag.hex()}，版本 {version}，ToC 0x{mask:x}）")
        if meta>8*1024*1024 or (size!=OPEN_SEGMENT and meta>size):
            raise InvalidLead(f"TDMS 段头长度不合法（字节 {at}，下一段偏移 {size}，元数据长度 {meta}）")
        return mask,size,meta

    def available_lead(self,at,finalized):
        try:
            fields=self.lead(at)
        except InvalidLead:
            if finalized:
                raise
            now=monotonic()
            if self.pending_lead is None or self.pending_lead[0]!=at:
                self.pending_lead=at,now
            if now-self.pending_lead[1]>=HEADER_WRITE_GRACE_S:
                raise
            self.reason="header_being_written"
            return None
        if fields is not None and self.pending_lead and self.pending_lead[0]==at:
            self.pending_lead=None
        if fields is None:
            self.reason="partial_header"
        return fields

    def read_segment(self, *, finalized=False):
        length=os.fstat(self.f.fileno()).st_size
        if length<self.offset:
            raise ValueError("The source TDMS shrank; start a new monitor session")
        if length-self.offset<LEAD.size:
            self.reason="partial_header" if length>self.offset else "next_segment"
            return None
        lead=self.available_lead(self.offset,finalized)
        if lead is None:
            return None
        mask,length_hint,meta=lead
        boundary=self.offset+LEAD.size+length_hint
        if length_hint==OPEN_SEGMENT or boundary>length:
            self.reason="incomplete_segment"
            return None
        # Only publish a segment once the writer declares a succeeding segment.
        # A finite, explicitly finalized offline file may consume the exact tail.
        if not(finalized and boundary==length):
            if length<boundary+LEAD.size:
                self.reason="awaiting_next_header"
                return None
            if self.available_lead(boundary,finalized) is None:
                return None
        data_pos=self.offset+LEAD.size+meta
        self.f.seek(self.offset+LEAD.size)
        metadata=self.f.read(meta)
        if not finalized and (len(metadata)!=meta or self.available_lead(self.offset,finalized)!=lead):
            self.reason="header_being_written"
            return None
        buf=BytesIO(metadata)
        seg=TdmsSegment(self.offset,mask,boundary,data_pos,False)
        updates=seg.read_segment_objects(buf,self.objects,None,self.previous)
        if seg.final_chunk_lengths_override is not None or buf.tell()!=meta:
            raise ValueError(f"TDMS segment {self.offset} has incomplete chunks or unexpected metadata")
        for key,items in (updates or {}).items():
            self.properties.setdefault(key,{}).update(items)
        self.objects.update((obj.path,obj) for obj in seg.ordered_objects)
        self.previous=seg
        self.offset=boundary
        self.pending_lead=None
        self.reason="reading"
        if not seg.num_chunks:
            return seg,()
        objects=[obj for obj in seg.ordered_objects if obj.has_data]
        paths=tuple(obj.path for obj in objects)
        if len(objects)<1 or any(obj.data_type!=DoubleFloat for obj in objects):
            raise ValueError("Live source supports already-scaled float64 voltage channels only")
        if len({int(obj.number_values) for obj in objects})!=1 or len(set(paths))!=len(paths):
            raise ValueError("Live TDMS has unequal or duplicate channel data")
        keys=[ObjectPath.from_string(path) for path in paths]
        if len({k.group for k in keys})!=1 or not all(k.is_channel for k in keys):
            raise ValueError("Live TDMS must have a single waveform group")
        props=[self.properties.get(path,{}) for path in paths]
        if any(any(k.startswith("NI_Scale") for k in p) for p in self.properties.values()):
            raise ValueError("Live input does not support TDMS scaling properties")
        ident=tuple((p.get("NI_ChannelName",key.channel),p.get("wf_start_time"),
                     p.get("wf_start_offset"),p.get("wf_increment"),p.get("unit_string","").lower())
                    for key,p in zip(keys,props))
        if (len({q[0] for q in ident})!=len(ident) or ident[0][1] is None
                or any(t!=ident[0][1] or offset!=0 or not isinstance(dt,(float,int,np.number))
                       or not np.isclose(dt,1/self.fs,rtol=1e-9,atol=0) or unit not in ("volts","v")
                       for _,t,offset,dt,unit in ident)):
            raise ValueError("Live TDMS requires matching channel clocks, 400 kSa/s and volts")
        if self.paths is None:
            self.paths,self.identity=paths,ident
            stamp=ident[0][1]
            self.start_utc=str(stamp.as_datetime64() if hasattr(stamp,"as_datetime64") else stamp)
        elif (self.paths,self.identity)!=(paths,ident):
            raise ValueError("Live TDMS format, time origin or physical channel order changed")
        return seg,paths

    def matrices(self,segment,paths):
        for chunk in segment.read_raw_data(self.f):
            try:
                channel_data=[chunk.channel_data[key].data for key in paths]
            except KeyError as exc:
                raise ValueError("A live TDMS chunk is missing a required channel") from exc
            count=int(next(obj.number_values for obj in segment.ordered_objects if obj.has_data))
            if not paths or any(len(x)!=count for x in channel_data):
                raise ValueError("A previously complete TDMS chunk became incomplete")
            self.samples+=count
            yield np.stack(channel_data)


def live_windows(path,cfg,*,cancelled=None,status=None,finalized=False,idle_timeout=None,poll_s=.05):
    """Yield channel names, then acquisition-time blocks; never send an incomplete window."""
    if not math.isfinite(poll_s) or poll_s<=0:
        raise ValueError("Invalid live poll interval")
    if idle_timeout is not None and (not math.isfinite(idle_timeout) or idle_timeout<=0):
        raise ValueError("Invalid live idle timeout")
    at=0
    tail=None
    last_progress=monotonic()
    with shared_read(path) as f:
        read=IncrementalSegments(f,cfg.fs)
        n=round(cfg.window_s*cfg.fs)
        while not(cancelled and cancelled()):
            if not os.path.samestat(os.fstat(f.fileno()),os.stat(path)):
                raise ValueError("The source TDMS was replaced; start a new monitor session")
            result=read.read_segment(finalized=finalized)
            if result is None:
                if finalized:
                    if read.reason!="next_segment":
                        raise ValueError(f"Finalized TDMS has an incomplete tail ({read.reason})")
                    break
                if status:
                    status("waiting",read.reason,read.samples/cfg.fs,read.start_utc)
                if idle_timeout is not None and monotonic()-last_progress>=idle_timeout:
                    break
                sleep(poll_s)
                continue
            last_progress=monotonic()
            seg,paths=result
            if not paths:
                continue
            if tail is None:
                tail=np.empty((len(paths),0))
                yield [v[0] for v in read.identity]
            for matrix in read.matrices(seg,paths):
                buffered=np.concatenate((tail,matrix),axis=1) if tail.size else matrix
                end=(buffered.shape[1]//n)*n
                tail=buffered[:,end:].copy()
                if status:
                    status("receiving","reading",read.samples/cfg.fs,read.start_utc)
                for i in range(0,end,n):
                    if cancelled and cancelled():
                        raise InterruptedError("Live monitor stopped")
                    at+=n
                    yield at/cfg.fs,buffered[:,i:i+n]
        if cancelled and cancelled():
            raise InterruptedError("Live monitor stopped")
