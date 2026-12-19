package com.nexustag.lab

import android.bluetooth.BluetoothAdapter
import android.bluetooth.BluetoothServerSocket
import android.bluetooth.BluetoothSocket
import android.nfc.Tag
import org.json.JSONObject
import java.io.BufferedReader
import java.io.InputStreamReader
import java.io.PrintWriter
import java.net.ServerSocket
import java.net.Socket
import java.util.UUID
import java.util.concurrent.Executors

/**
 * JSON-lines bridge: one JSON object per line in, one JSON object per line out.
 * Identical protocol to the PC SimulatorTransport, so the Windows app is
 * transport-agnostic. TCP binds 127.0.0.1 only (ADB-reverse tunnel from PC).
 */
class BridgeServer(private val tagProvider: () -> Tag?) {

    companion object {
        const val TCP_PORT = 18765
        val SPP_UUID: UUID = UUID.fromString("B8F61372-3D5B-4E2B-9C1A-4D2E7A91C001")
    }

    private val executor = Executors.newCachedThreadPool()
    @Volatile private var running = false
    private var serverSocket: ServerSocket? = null
    private var btSocket: BluetoothServerSocket? = null

    fun startTcp(onStatus: (String) -> Unit) {
        running = true
        executor.execute {
            try {
                serverSocket = ServerSocket(TCP_PORT, 5, java.net.InetAddress.getByName("0.0.0.0"))
                onStatus("Bridge listening on 0.0.0.0:$TCP_PORT — connect from PC over Wi-Fi (or adb reverse tcp:$TCP_PORT tcp:$TCP_PORT)")
                while (running) {
                    val client = serverSocket!!.accept()
                    executor.execute { handle(client, onStatus) }
                }
            } catch (e: Exception) {
                if (running) onStatus("TCP bridge stopped: ${e.message}")
            }
        }
    }

    fun startBluetoothSpp(onStatus: (String) -> Unit) {
        running = true
        executor.execute {
            try {
                val adapter = BluetoothAdapter.getDefaultAdapter() ?: return@execute
                @Suppress("MissingPermission")
                btSocket = adapter.listenUsingRfcommWithServiceRecord("NFC Nexus Bridge", SPP_UUID)
                onStatus("Bluetooth SPP listening — pair from Windows, then select its COM port in the PC app.")
                while (running) {
                    @Suppress("MissingPermission")
                    val client: BluetoothSocket = btSocket!!.accept()
                    executor.execute { handle(client, onStatus) }
                }
            } catch (e: Exception) {
                if (running) onStatus("Bluetooth bridge stopped: ${e.message}")
            }
        }
    }

    fun stop() {
        running = false
        try { serverSocket?.close() } catch (_: Exception) {}
        try { btSocket?.close() } catch (_: Exception) {}
    }

    private fun handle(client: Socket, onStatus: (String) -> Unit) {
        client.use { sock ->
            val reader = BufferedReader(InputStreamReader(sock.getInputStream()))
            val writer = PrintWriter(sock.getOutputStream(), true)
            while (running) {
                val line = reader.readLine() ?: break
                if (line.isBlank()) continue
                val resp = dispatch(JSONObject(line))
                writer.println(resp.toString())
            }
        }
    }

    private fun handle(client: BluetoothSocket, onStatus: (String) -> Unit) {
        client.use { sock ->
            val reader = BufferedReader(InputStreamReader(sock.inputStream))
            val writer = PrintWriter(sock.outputStream, true)
            while (running) {
                val line = reader.readLine() ?: break
                if (line.isBlank()) continue
                writer.println(dispatch(JSONObject(line)).toString())
            }
        }
    }

    fun dispatch(cmd: JSONObject): JSONObject {
        val op = (cmd.optString("op") ?: cmd.optString("command")).uppercase()
        val tag = tagProvider()
        fun err(msg: String) = JSONObject().put("ok", false).put("error", msg)
        fun ok(map: Map<String, Any>): JSONObject {
            val o = JSONObject().put("ok", true)
            map.forEach { (k, v) -> o.put(k, v) }
            return o
        }
        return try {
            when (op) {
                "PING" -> ok(mapOf("pong" to true, "device" to "Android phone (NFC Nexus Bridge)",
                                   "transport" to "phone-bridge"))
                "GET_DEVICE_INFO" -> ok(mapOf("device" to JSONObject()
                    .put("name", android.os.Build.MODEL)
                    .put("manufacturer", android.os.Build.MANUFACTURER)
                    .put("android", android.os.Build.VERSION.RELEASE)
                    .put("nfc_available", true)
                    .put("note", "Tech support is whatever Tag.techList reports on POLL_TAG for your tag — chipsets differ (see README).")))
                "POLL_TAG" -> if (tag == null) err("No tag in reader field. Hold a tag at the phone and retry.")
                    else {
                        val s = NfcDispatcher.snapshot(tag)
                        ok(mapOf("tag" to JSONObject()
                            .put("uid", s.uidHex).put("android_techs", s.techs)
                            .put("sak", s.sak ?: JSONObject.NULL)
                            .put("atqa", s.atqaHex ?: "")
                            .put("ats", s.atsHex ?: "")
                            .put("ndef_hex", NfcDispatcher.readNdefHex(tag) ?: "")))
                    }
                "READ_MEMORY" -> { if (tag == null) err("No tag") else ok(NfcDispatcher.readMemory(tag, cmd.optInt("offset", 0), cmd.optInt("length", 64))) }
                "WRITE_BLOCK" -> { if (tag == null) err("No tag") else ok(NfcDispatcher.writeBlock(tag, cmd.optInt("unit", cmd.optInt("block", 0)), cmd.optString("data_hex"))) }
                "APDU" -> { if (tag == null) err("No tag") else ok(NfcDispatcher.apdu(tag, cmd.optString("apdu_hex"))) }
                "ISO15693" -> { if (tag == null) err("No tag") else ok(NfcDispatcher.iso15693(tag, cmd.optString("command_hex"))) }
                "AUTHENTICATE" -> { if (tag == null) err("No tag") else ok(NfcDispatcher.authenticateClassic(tag,
                    cmd.optInt("sector", 0), cmd.optString("key_hex"), cmd.optBoolean("use_key_b", false))) }
                "WRITE_NDEF" -> { if (tag == null) err("No tag") else ok(NfcDispatcher.writeNdef(tag, cmd.optString("ndef_hex"))) }
                "FORMAT_NDEF" -> { if (tag == null) err("No tag") else ok(NfcDispatcher.formatNdef(tag,
                    if (cmd.has("text")) cmd.optString("text") else null)) }
                "READ_NDEF" -> { if (tag == null) err("No tag") else ok(mapOf("ndef_hex" to (NfcDispatcher.readNdefHex(tag) ?: ""))) }
                else -> err("Unsupported op on phone bridge: $op")
            }
        } catch (e: Exception) {
            err("Phone bridge error: ${e.message}")
        }
    }
}
