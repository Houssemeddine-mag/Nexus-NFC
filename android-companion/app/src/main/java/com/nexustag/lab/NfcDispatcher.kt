package com.nexustag.lab

import android.nfc.NdefMessage
import android.nfc.NdefRecord
import android.nfc.Tag
import android.nfc.tech.*

data class TagSnapshot(
    val uidHex: String,
    val techs: List<String>,
    val sak: Int? = null,
    val atqaHex: String? = null,
    val atsHex: String? = null,
)

/** Per-technology NFC operations. Every operation uses the *current* tag captured
 *  by Reader Mode in MainActivity. Failures are returned as JSON errors so the
 *  PC app can show the phone/chipset limitation instead of hanging. */
object NfcDispatcher {

    fun snapshot(tag: Tag): TagSnapshot {
        var sak: Int? = null
        var atqaHex: String? = null
        var atsHex: String? = null
        try {
            NfcA.get(tag)?.let {
                sak = it.sak.toInt()
                atqaHex = it.atqa?.joinToString("") { b -> "%02X".format(b) }
            }
            IsoDep.get(tag)?.let { atsHex = it.historicalBytes?.joinToString("") { b -> "%02X".format(b) } }
            MifareClassic.get(tag)?.let { if (sak == null) sak = it.type.toInt() }
        } catch (_: Exception) { /* chipset-dependent; inspector on PC tolerates nulls */ }
        return TagSnapshot(
            uidHex = tag.id.joinToString("") { "%02X".format(it) },
            techs = tag.techList.toList(),
            sak = sak, atqaHex = atqaHex, atsHex = atsHex,
        )
    }

    private fun hexToBytes(hex: String): ByteArray {
        val s = hex.filter { it.isDigit() || it.lowercaseChar() in 'a'..'f' }
        require(s.length % 2 == 0) { "Hex length must be even" }
        return ByteArray(s.length / 2) { s.substring(it * 2, it * 2 + 2).toInt(16).toByte() }
    }

    private fun bytesToHex(b: ByteArray) = b.joinToString("") { "%02X".format(it) }

    fun readMemory(tag: Tag, offset: Int, length: Int): Map<String, Any> {
        // Type 2 flat pages via MifareUltralight/NfcA readPages where available.
        MifareUltralight.get(tag)?.use { ul ->
            val out = mutableListOf<Byte>()
            var page = offset / 4
            while (out.size < length) { out.addAll(ul.readPages(page).toList()); page++ }
            return mapOf("ok" to true, "data_hex" to bytesToHex(out.take(length).toByteArray()))
        }
        MifareClassic.get(tag)?.use { mc ->
            val block = offset / 16
            require(mc.authenticateSectorWithKeyA(block / 4, MifareClassic.KEY_DEFAULT)) { "Classic: sector auth failed (key/chipset). Use PC Security Lab flow with your key." }
            val data = mc.readBlock(block)
            return mapOf("ok" to true, "data_hex" to bytesToHex(data.copyOfRange(offset % 16, minOf(16, offset % 16 + length))))
        }
        NfcV.get(tag)?.let { v ->
            val uid = v.tag.id
            val out = mutableListOf<Byte>()
            var block = offset / 4
            while (out.size < length) {
                // Read Single Block: flags 0x02, cmd 0x20, UID, block#
                val resp = v.transceive(byteArrayOf(0x02, 0x20) + uid + byteArrayOf(block.toByte()))
                require(resp.isNotEmpty() && resp[0].toInt() and 0x01 == 0) { "ISO15693 read failed at block $block (error flags ${resp.firstOrNull()})." }
                out.addAll(resp.drop(1).toList()); block++
            }
            return mapOf("ok" to true, "data_hex" to bytesToHex(out.take(length).toByteArray()))
        }
        Ndef.get(tag)?.let { ndef ->
            val msg = ndef.cachedNdefMessage ?: ndef.getCachedNdefMessage()
            val ndefBytes = msg?.toByteArray() ?: ByteArray(0)
            return mapOf("ok" to true, "ndef_hex" to bytesToHex(ndefBytes), "data_hex" to bytesToHex(ndefBytes))
        }
        return mapOf("ok" to false, "error" to "No flat-memory API for this tag on this phone. Use APDU (IsoDep) or NfcV commands.")
    }

    fun writeBlock(tag: Tag, unit: Int, dataHex: String): Map<String, Any> {
        val data = hexToBytes(dataHex)
        MifareUltralight.get(tag)?.use { ul -> ul.writePage(unit, data); return mapOf("ok" to true, "unit" to unit) }
        MifareClassic.get(tag)?.use { mc ->
            require(mc.authenticateSectorWithKeyB(unit / 4, MifareClassic.KEY_DEFAULT)) { "Classic: sector auth (KeyB) failed." }
            mc.writeBlock(unit, data); return mapOf("ok" to true, "unit" to unit)
        }
        if (NfcV.get(tag) != null) return writeNfcVBlock(tag, unit, dataHex)
        return mapOf("ok" to false, "error" to "Write not exposed for this tag tech on this phone.")
    }

    fun apdu(tag: Tag, apduHex: String): Map<String, Any> {
        val isoDep = IsoDep.get(tag) ?: return mapOf("ok" to false, "error" to "Tag is not IsoDep (ISO14443-4).")
        val resp = isoDep.transceive(hexToBytes(apduHex))
        return mapOf("ok" to true, "response_hex" to bytesToHex(resp))
    }

    fun iso15693(tag: Tag, cmdHex: String): Map<String, Any> {
        val nfcV = NfcV.get(tag) ?: return mapOf("ok" to false, "error" to "Tag is not NfcV (ISO15693) on this phone.")
        val resp = nfcV.transceive(hexToBytes(cmdHex))
        return mapOf("ok" to true, "response_hex" to bytesToHex(resp))
    }

    fun readNdefHex(tag: Tag): String? {
        return try {
            val ndef = Ndef.get(tag) ?: return null
            val msg = ndef.cachedNdefMessage ?: ndef.getCachedNdefMessage()
            msg?.toByteArray()?.let { bytesToHex(it) }
        } catch (_: Exception) { null }
    }

    /** Write a complete NDEF message (hex) — the friendly phone path used by the PC
     *  app's Write & Verify flow. The tag itself enforces locks/password; failures
     *  (e.g. TagLost / FormatException on a locked tag) are returned as errors. */
    fun writeNdef(tag: Tag, ndefHex: String): Map<String, Any> {
        val ndef = Ndef.get(tag) ?: return mapOf("ok" to false, "error" to "Tag does not expose NDEF on this phone. Use WRITE_BLOCK (flat pages) instead.")
        val message = NdefMessage(hexToBytes(ndefHex))
        ndef.connect()
        try {
            val max = ndef.maxSize
            require(message.toByteArray().size <= max) { "NDEF message (${message.toByteArray().size}B) exceeds tag capacity ($max)." }
            if (ndef.isWritable) ndef.writeNdefMessage(message) else return mapOf("ok" to false, "error" to "Tag reports NOT writable (locked or read-only).")
            return mapOf("ok" to true, "written_bytes" to message.toByteArray().size)
        } finally { try { ndef.close() } catch (_: Exception) {} }
    }

    /** Format a blank/foreign tag as NDEF (Type 2/5 via NdefFormatable). Irreversible
     *  for previous content — the PC app confirms with the operator before sending. */
    fun formatNdef(tag: Tag, text: String?): Map<String, Any> {
        val fmt = NdefFormatable.get(tag) ?: return mapOf("ok" to false, "error" to "Tag cannot be NDEF-formatted by this phone (not NdefFormatable).")
        val record = if (text.isNullOrEmpty()) null else NdefRecord.createTextRecord("en", text)
        val message = if (record == null) null else NdefMessage(record)
        fmt.connect()
        try {
            fmt.format(message)
            return mapOf("ok" to true, "formatted" to true)
        } finally { try { fmt.close() } catch (_: Exception) {} }
    }

    fun writeNfcVBlock(tag: Tag, block: Int, dataHex: String): Map<String, Any> {
        val nfcV = NfcV.get(tag) ?: return mapOf("ok" to false, "error" to "Not an NfcV (ISO15693) tag on this phone.")
        // Write Single Block: flags(0x02 addressed) cmd 0x21 UID(8) block# data(4)
        val uid = NfcV.get(tag).tag.id
        val cmd = byteArrayOf(0x02, 0x21) + uid + byteArrayOf(block.toByte()) + hexToBytes(dataHex)
        val resp = nfcV.transceive(cmd)
        val ok = resp.isNotEmpty() && resp[0].toInt() and 0x01 == 0
        return mapOf("ok" to ok, "response_hex" to bytesToHex(resp))
    }

    /** Authenticate a MIFARE Classic sector with a key THE OPERATOR SUPPLIED.
     *  No key search/recovery is performed anywhere in this codebase. */
    fun authenticateClassic(tag: Tag, sector: Int, keyHex: String, useKeyB: Boolean): Map<String, Any> {
        val mc = MifareClassic.get(tag) ?: return mapOf("ok" to false, "error" to "Not a MIFARE Classic tag.")
        val key = hexToBytes(keyHex)
        val ok = if (useKeyB) mc.authenticateSectorWithKeyB(sector, key) else mc.authenticateSectorWithKeyA(sector, key)
        return mapOf("ok" to ok, "authenticated" to ok, "sector" to sector,
            "note" to if (ok) "Sector authenticated." else "Auth failed — wrong key, access bits, or chipset restriction (check GET_DEVICE_INFO).")
    }
}
