package app.sentra.mobile

import android.app.Application
import app.sentra.mobile.data.ChatRepository
import app.sentra.mobile.data.db.SentraDatabase
import app.sentra.mobile.data.model.DemoData
import app.sentra.mobile.data.transport.NoPathTransport
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch

class SentraApp : Application() {
    val appScope = CoroutineScope(SupervisorJob() + Dispatchers.Default)

    lateinit var chatRepository: ChatRepository
        private set

    override fun onCreate() {
        super.onCreate()
        val db = SentraDatabase.create(this)
        chatRepository = ChatRepository(db.messageDao(), NoPathTransport(), DemoData.me)
        appScope.launch { chatRepository.seedIfEmpty() }
    }
}
