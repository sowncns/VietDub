
#[repr(C)]
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Clip { start: i32, end: i32 }

// The caller owns n initialized clips and one spare slot. All times are ms.
#[no_mangle]
pub unsafe extern "C" fn edit_clips(ptr: *mut Clip, n: usize, limit: i32,
                                    op: i32, index: usize, value: i32) -> usize {
    if ptr.is_null() || n == 0 || n > 4096 || index >= n { return 0; }
    let a = core::slice::from_raw_parts_mut(ptr, n + 1);
    let mut used = n;
    let c = a[index];
    match op {
        0 => (),
        1 if n < 4096 && c.start < value && value < c.end => {
            for j in (index..n).rev() { a[j+1] = a[j]; }
            a[index].end = value;
            a[index+1].start = value;
            used += 1;
        }
        2 if n > 1 => {
            for j in index+1..n { a[j-1] = a[j]; }
            used -= 1;
        }
        3 if value >= 0 && (value as usize) < n => {
            let dest = value as usize;
            for j in index..dest { a[j] = a[j+1]; }
            for j in (dest..index).rev() { a[j+1] = a[j]; }
            a[dest] = c;
        }
        4 => a[index].start = value,
        5 => a[index].end = value,
        6 if index+1 < n && c.end == a[index+1].start => {
            a[index].end = a[index+1].end;
            for j in index+2..n { a[j-1] = a[j]; }
            used -= 1;
        }
        _ => return 0,
    }
    let mut total = 0_i64;
    for i in 0..used {
        let clip = a[i];
        if clip.start < 0 || clip.end > limit || clip.start >= clip.end { return 0; }
        total += i64::from(clip.end - clip.start);
    }
    if total > i64::from(limit) { return 0; }
    used
}

#[test]
fn edits() {
    let mut clips = [Clip { start: 0, end: 1000 }; 4];
    let p = clips.as_mut_ptr();
    unsafe {
        assert_eq!(edit_clips(p,1,1000,1,0,0),0);
        assert_eq!(edit_clips(p,1,1000,1,0,400),2);
        assert_eq!(edit_clips(p,2,1000,6,0,0),1);
        assert_eq!(clips[0].end,1000);
        assert_eq!(edit_clips(p,1,1000,1,0,400),2);
        assert_eq!(edit_clips(p,2,1000,3,1,0),2);
        assert_eq!(edit_clips(p,2,1000,4,0,500),2);
        assert_eq!(edit_clips(p,2,1000,5,1,300),2);
        assert_eq!(clips[0],Clip{start:500,end:1000});
        assert_eq!(edit_clips(p,2,1000,4,0,400),2);
        assert_eq!(edit_clips(p,2,1000,5,1,400),2);
        assert_eq!(clips[0].start,400);
        assert_eq!(clips[1].end,400);
        assert_eq!(edit_clips(p,2,1000,5,1,300),2);
        assert_eq!(edit_clips(p,2,1000,2,0,0),1);
        assert_eq!(clips[0],Clip{start:0,end:300});
        assert_eq!(edit_clips(p,1,1000,2,0,0),0);
    }
}
