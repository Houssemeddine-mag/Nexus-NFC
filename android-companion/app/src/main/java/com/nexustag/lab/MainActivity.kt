package com.nexustag.lab

import android.app.Activity
import android.nfc.NfcAdapter
import android.nfc.Tag
import android.os.Bundle
import android.widget.Button
import android.widget.LinearLayout
import android.widget.TextView

/**
 * NFC Nexus Bridge (Android).
 * Reader Mode keeps the current tag available to BridgeServer threads.
 * BLE GATT server (Nordic UART UUIDs 6E400001/2/3-...EA9-E50E24DCCA9E) is the
 * documented follow-up; TCP-over-ADB (USB) and Bluetooth SPP are complete.
 */
class MainActivity : Activity() {

    private var nfcAdapter: NfcAdapter? = null
    private lateinit var status: TextView
    private var bridge: BridgeServer? = null

    @Volatile private var currentTag: Tag? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        status = TextView(this).apply { textSize = 15f; setPadding(32, 32, 32, 32) }
        val startUsb = Button(this).apply { text = "Start bridge (TCP 18765)" }
        val startBt = Button(this).apply { text = "Start Bluetooth SPP bridge" }
        val stopBtn = Button(this).apply { text = "Stop bridges" }
        setContentView(LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            addView(status); addView(startUsb); addView(startBt); addView(stopBtn)
        })

        nfcAdapter = NfcAdapter.getDefaultAdapter(this)
        if (nfcAdapter == null) {
            status.text = "This phone has no NFC. The PC app's Simulator still works."
            return
        }
        status.text = "NFC ready. Start a bridge, then hold a tag at the phone and Poll from the PC app.\n\n" +
                "USB/Wi-Fi: start this bridge, then run on PC:\n  adb reverse tcp:18765 tcp:18765\n" +
                "Bluetooth: pair this phone with Windows, start SPP here, pick the COM port in the PC app."
        // Auto-start the USB/Wi-Fi bridge so the PC can connect without touching the screen
        // (handy when the phone is locked or mounted out of reach).
        startBridgesIfNeeded()
        bridge?.startTcp(::setStatus)

        startUsb.setOnClickListener { startBridgesIfNeeded(); bridge?.startTcp(::setStatus) }
        startBt.setOnClickListener { startBridgesIfNeeded(); bridge?.startBluetoothSpp(::setStatus) }
        stopBtn.setOnClickListener { bridge?.stop(); bridge = null; setStatus("Bridges stopped.") }
    }

    private fun startBridgesIfNeeded() {
        if (bridge == null) bridge = BridgeServer { currentTag }
    }

    private fun setStatus(msg: String) {
        runOnUiThread { status.text = msg + "\n\nCurrent tag: " + (currentTag?.let {
            NfcDispatcher.snapshot(it).uidHex
        } ?: "(none — hold a tag at the phone)") }
    }

    override fun onResume() {
        super.onResume()
        // Reader Mode: NFC-A/B/F/V. NDEF check stays ON (do not set SKIP_NDEF_CHECK).
        val flags = NfcAdapter.FLAG_READER_NFC_A or NfcAdapter.FLAG_READER_NFC_B or
                NfcAdapter.FLAG_READER_NFC_F or NfcAdapter.FLAG_READER_NFC_V
        nfcAdapter?.enableReaderMode(this, { tag ->
            currentTag = tag
            setStatus("Tag detected: " + NfcDispatcher.snapshot(tag).uidHex)
        }, flags, null)
    }

    override fun onPause() {
        super.onPause()
        nfcAdapter?.disableReaderMode(this)
    }
}
