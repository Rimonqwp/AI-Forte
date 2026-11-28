"""Streaming KuGou v2/v3 decoding; no account, network or client database access.

v2 tables adapted from https://github.com/onavcn/kugou-audio-unlock
v3 algorithm adapted from https://github.com/Aaron-gx/KGG-Decryptor
See KUGOU-LICENSES.txt for upstream MIT notices.
"""
import hashlib
import struct

KGM_MAGIC = bytes.fromhex('7cd532eb86027f4ba8afa68e0fff9914')
VPR_MAGIC = bytes.fromhex('0528bc96e9e45a4391aabdd07af53631')
SUFFIXES = {'.kgm', '.kgma', '.vpr', '.kge'}
KEY_REQUIRED = ('这是酷狗的新式加密音频（KGG / KGM v5），需要原下载设备的歌曲密钥。'
                '请使用原设备上的 KGG Decryptor（github.com/Aaron-gx/KGG-Decryptor）转换为 MP3 / FLAC 后上传；仅修改后缀无效。')

class KugouError(ValueError):
    pass

TABLE_SIZE = 272

table1 = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 33, 1, 97, 1, 33, 1, 225, 1, 33, 1, 97, 1, 33, 1, 210, 35, 2, 2, 66, 66, 2, 2, 194, 194, 2, 2, 66, 66, 2, 2, 211, 211, 2, 3, 99, 67, 99, 3, 227, 195, 227, 3, 99, 67, 99, 3, 148, 180, 148, 101, 4, 4, 4, 4, 132, 132, 132, 132, 4, 4, 4, 4, 149, 149, 149, 149, 4, 5, 37, 5, 229, 133, 165, 133, 229, 5, 37, 5, 214, 182, 150, 182, 214, 39, 6, 6, 198, 198, 134, 134, 198, 198, 6, 6, 215, 215, 151, 151, 215, 215, 6, 7, 231, 199, 231, 135, 231, 199, 231, 7, 24, 56, 24, 120, 24, 56, 24, 233, 8, 8, 8, 8, 8, 8, 8, 8, 25, 25, 25, 25, 25, 25, 25, 25, 8, 9, 41, 9, 105, 9, 41, 9, 218, 58, 26, 58, 90, 58, 26, 58, 218, 43, 10, 10, 74, 74, 10, 10, 219, 219, 27, 27, 91, 91, 27, 27, 219, 219, 10, 11, 107, 75, 107, 11, 156, 188, 156, 124, 28, 60, 28, 124, 156, 188, 156, 109, 12, 12, 12, 12, 157, 157, 157, 157, 29, 29, 29, 29, 157, 157, 157, 157, 12, 13, 45, 13, 222, 190, 158, 190, 222, 62, 30, 62, 222, 190, 158, 190, 222, 47, 14, 14, 223, 223, 159, 159, 223, 223, 31, 31, 223, 223, 159, 159, 223, 223, 14, 15, 0, 32, 0, 96, 0, 32, 0, 224, 0, 32, 0, 96, 0, 32, 0, 241]
table2 = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 35, 1, 103, 1, 35, 1, 239, 1, 35, 1, 103, 1, 35, 1, 223, 33, 2, 2, 70, 70, 2, 2, 206, 206, 2, 2, 70, 70, 2, 2, 222, 222, 2, 3, 101, 71, 101, 3, 237, 207, 237, 3, 101, 71, 101, 3, 157, 191, 157, 99, 4, 4, 4, 4, 140, 140, 140, 140, 4, 4, 4, 4, 156, 156, 156, 156, 4, 5, 39, 5, 235, 141, 175, 141, 235, 5, 39, 5, 219, 189, 159, 189, 219, 37, 6, 6, 202, 202, 142, 142, 202, 202, 6, 6, 218, 218, 158, 158, 218, 218, 6, 7, 233, 203, 233, 143, 233, 203, 233, 7, 25, 59, 25, 127, 25, 59, 25, 231, 8, 8, 8, 8, 8, 8, 8, 8, 24, 24, 24, 24, 24, 24, 24, 24, 8, 9, 43, 9, 111, 9, 43, 9, 215, 57, 27, 57, 95, 57, 27, 57, 215, 41, 10, 10, 78, 78, 10, 10, 214, 214, 26, 26, 94, 94, 26, 26, 214, 214, 10, 11, 109, 79, 109, 11, 149, 183, 149, 123, 29, 63, 29, 123, 149, 183, 149, 107, 12, 12, 12, 12, 148, 148, 148, 148, 28, 28, 28, 28, 148, 148, 148, 148, 12, 13, 47, 13, 211, 181, 151, 181, 211, 61, 31, 61, 211, 181, 151, 181, 211, 45, 14, 14, 210, 210, 150, 150, 210, 210, 30, 30, 210, 210, 150, 150, 210, 210, 14, 15, 0, 34, 0, 102, 0, 34, 0, 238, 0, 34, 0, 102, 0, 34, 0, 254]
tableV2 = [184, 213, 61, 178, 233, 175, 120, 140, 131, 51, 113, 81, 118, 160, 205, 55, 47, 62, 53, 141, 169, 190, 152, 183, 231, 140, 34, 206, 90, 97, 223, 104, 105, 137, 254, 165, 182, 222, 169, 119, 252, 200, 189, 189, 229, 109, 62, 90, 54, 239, 105, 78, 190, 225, 233, 102, 28, 243, 217, 2, 182, 242, 18, 155, 68, 208, 111, 185, 53, 137, 182, 70, 109, 115, 130, 6, 105, 193, 237, 215, 133, 194, 48, 223, 162, 98, 190, 121, 45, 98, 98, 61, 13, 126, 190, 72, 137, 35, 2, 160, 228, 213, 117, 81, 50, 2, 83, 253, 22, 58, 33, 59, 22, 15, 195, 178, 187, 179, 226, 186, 58, 61, 19, 236, 246, 1, 69, 132, 165, 112, 15, 147, 73, 12, 100, 205, 49, 213, 204, 76, 7, 1, 158, 0, 26, 35, 144, 191, 136, 30, 59, 171, 166, 62, 196, 115, 71, 16, 126, 59, 94, 188, 227, 0, 132, 255, 9, 212, 224, 137, 15, 91, 88, 112, 79, 251, 101, 216, 92, 83, 27, 211, 200, 198, 191, 239, 152, 176, 80, 79, 15, 234, 229, 131, 88, 140, 40, 44, 132, 103, 205, 208, 158, 71, 219, 39, 80, 202, 244, 99, 99, 232, 151, 127, 27, 75, 12, 194, 193, 33, 76, 204, 88, 245, 148, 82, 163, 243, 211, 224, 104, 244, 0, 35, 243, 94, 10, 123, 147, 221, 171, 18, 178, 19, 232, 132, 215, 167, 159, 15, 50, 76, 85, 29, 4, 54, 82, 220, 3, 243, 249, 78, 66, 233, 61, 97, 239, 124, 182, 179, 147, 80]
vprKey = [37, 223, 232, 166, 117, 30, 117, 14, 47, 128, 243, 45, 184, 182, 227, 17, 0]



def _md5_key(data):
    digest = hashlib.md5(data).digest()
    return b''.join(digest[i:i+2] for i in range(14, -1, -2))


def _audio_suffix(head):
    if head.startswith(b'fLaC'): return '.flac'
    if head.startswith(b'ID3') or (len(head) > 1 and head[0] == 255 and head[1] & 224 == 224): return '.mp3'
    if head.startswith(b'RIFF') and head[8:12] == b'WAVE': return '.wav'
    if head.startswith(b'OggS'): return '.ogg'
    if head[4:8] == b'ftyp': return '.m4a'
    raise KugouError('酷狗音频转换结果无法识别，文件可能损坏或使用了暂不支持的加密版本。')


def decode(source, output):
    """Decode to a separate file in bounded blocks; remove incomplete output on failure."""
    try:
        with source.open('rb') as src:
            header = src.read(60)
            if len(header) != 60 or header[:16] not in (KGM_MAGIC, VPR_MAGIC):
                raise KugouError('无效的酷狗文件头，请确认文件已完整下载。')
            start, version, slot = struct.unpack_from('<III', header, 16)
            if version == 5:
                raise KugouError(KEY_REQUIRED)
            if version not in (2, 3):
                raise KugouError(f'暂不支持酷狗加密版本 {version}，请先转换为 MP3 / FLAC。')
            if start < 60 or start >= source.stat().st_size:
                raise KugouError('酷狗文件音频偏移无效，文件可能已损坏。')
            if version == 3 and slot != 1:
                raise KugouError(f'暂不支持酷狗加密槽位 {slot}，请先转换为 MP3 / FLAC。')
            key = (_md5_key(header[44:60]) + b'\x6b') if version == 3 else header[28:44] + b'\0'
            slot_key = _md5_key(bytes.fromhex('6c2c2f27'))
            src.seek(start)
            offset = 0
            with output.open('wb') as out:
                while block := src.read(65536):
                    decoded = bytearray(len(block))
                    for n, byte in enumerate(block):
                        i = offset + n
                        if version == 3:
                            value = byte ^ key[i % 17]
                            value ^= (value & 15) << 4
                            decoded[n] = value ^ slot_key[i % 16] ^ ((i ^ (i >> 8) ^ (i >> 16) ^ (i >> 24)) & 255)
                        else:
                            mask, pos = 0, i >> 4
                            while pos >= 17:
                                mask ^= table1[pos % TABLE_SIZE]
                                pos >>= 4
                                mask ^= table2[pos % TABLE_SIZE]
                                pos >>= 4
                            value = byte ^ key[i % 17] ^ tableV2[i % TABLE_SIZE] ^ mask
                            value ^= (value & 15) << 4
                            if header[:16] == VPR_MAGIC:
                                value ^= vprKey[i % 17]
                            decoded[n] = value
                    if offset == 0:
                        suffix = _audio_suffix(decoded[:16])
                    out.write(decoded)
                    offset += len(block)
            return suffix
    except BaseException:
        output.unlink(missing_ok=True)
        raise
