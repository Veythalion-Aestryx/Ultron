"""Optional outbound speech. The Mac's own Keychain holds the API credential."""
import re
import requests
from .credentials import keychain

SERVICE = 'Ultron Mac · ElevenLabs'
ACCOUNT = 'ELEVENLABS_API_KEY'
EXAMPLES = {'en':'Good evening, Architect. All systems online. Chaos, as requested, is optional.',
            'zh':'晚上好，指挥官。所有系统已就绪。今天我们要解决哪个宇宙难题？'}


def voice_id(value):
    if not isinstance(value,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,100}',value):
        raise ValueError('Choose an ElevenLabs voice first.')
    return value


class Eleven:
    def __init__(self):
        self.key = None
        self.notice = ''
        self.prompt = False

    def request(self, method, path, **kwargs):
        if self.key is None:
            try:
                self.key = keychain().get_password(SERVICE,ACCOUNT) or ''
            except Exception:
                raise ValueError('Could not read Keychain. Set the ElevenLabs key in the app.') from None
        if not self.key:
            raise ValueError('Set your ElevenLabs key first, then load voices.')
        try:
            reply = requests.request(method, 'https://api.elevenlabs.io'+path,
                headers={'xi-api-key':self.key}, timeout=(5,25), allow_redirects=False, **kwargs)
        except requests.RequestException:
            raise ValueError('Unable to reach ElevenLabs.') from None
        if reply.status_code != 200:
            hint={401:'Check key permissions and credits.',403:'Check access to this voice and API permissions.',
                  429:'Check credits or retry later.'}.get(reply.status_code,'Check your voice selection.')
            raise ValueError(f'ElevenLabs {reply.status_code}. {hint}')
        return reply

    def voices(self):
        params={'page_size':100}
        voices={}
        for _ in range(20):
            response=self.request('GET','/v2/voices',params=dict(params))
            try:
                page=response.json()
                for v in page['voices']:
                    key=voice_id(v['voice_id'])
                    labels=v.get('labels') or {}
                    details=' · '.join(str(labels[k]) for k in ('gender','accent','description') if labels.get(k))
                    voices[key]={'id':key,'name':v['name']+(' — '+details if details else '')}
                if not page.get('has_more') or not page.get('next_page_token'):
                    break
                params['next_page_token']=page['next_page_token']
            except (ValueError,KeyError,TypeError):
                raise ValueError('Unexpected voice list from ElevenLabs.') from None
        return sorted(voices.values(),key=lambda v:v['name'].casefold())

    def synthesize(self,text,selected):
        response=self.request('POST','/v1/text-to-speech/'+voice_id(selected),
            params={'output_format':'mp3_44100_128'},json={'text':text,'model_id':'eleven_multilingual_v2',
            'voice_settings':{'stability':0.48,'similarity_boost':0.78,'style':0.22,'use_speaker_boost':True}})
        if not response.content or not response.headers.get('Content-Type','').startswith('audio/'):
            raise ValueError('ElevenLabs returned no playable audio.')
        return response.content
