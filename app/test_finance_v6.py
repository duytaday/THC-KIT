import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from engine import media
from finance_v6 import ID,LOCK,compile_episode,digest,request
from navy_review import review


class FinanceWorkflow(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        image=self.root/'stock';image.write_bytes(b'development fixture only')
        components=['brand_intro','chart_demo','broll','explain','cta']
        roles=['introduction','demo','cutaway','explanation','cta']
        spans={str(i):dict(start=str(6*i),end=str(6*i+6),text='Bạn sẽ chọn gì? Bình luận và theo dõi.') for i in range(5)}
        self.packet=dict(episode='other',source_sha256='a'*64,transcript_sha256='b'*64,style_lock=LOCK,
                         source={'duration':'30'},cut_policy='continuous',spans=spans)
        scenes=[dict(id='scene'+str(i),role=r,component=c,span=str(i),endFrame=180*(i+1),headline=['Chi phí','trong ví dụ'],
                     reason='Minh họa câu đang được nói',props={}) for i,(r,c) in enumerate(zip(roles,components))]
        scenes[1].update(factId='f',assetIds={'goods':'photo'},props={'imageKeys':['goods']})
        scenes[2].update(assetIds={'broll':'photo'},selection=dict(reason='direct action',score=4,keyword='groceries',concept='purchasing power'))
        scenes[3]['props']=dict(title='Cơ chế',steps=[dict(title=str(i),detail='bước tiếp theo') for i in range(3)])
        scenes[4].update(actionSpans=['4'],props={'question':['Bạn chọn gì?','Vì sao?']})
        self.brief=dict(template=ID,episode='other',source_sha256='a'*64,transcript_sha256='b'*64,
                        assets={'photo':dict(path=str(image),sha256=media.sha(image),provenance='local test',license='owned')},
                        facts={'f':dict(classification='HYPOTHETICAL',spans=['1'],formula='discount_purchasing_power',
                                    principal=500,rate=.02,years=6,title='Sức mua',unit='triệu đồng')},scenes=scenes)

    def compile(self):
        return compile_episode(self.packet,self.brief)

    def test_new_episode(self):
        p,t=self.compile()
        self.assertFalse(t['blockers'])
        self.assertEqual(t['frames'],900)
        self.assertEqual(p['scenes'][0]['props']['name'],'DƯƠNG QUANTECHCAP')
        self.assertEqual(request(self.packet)['schema']['properties']['template']['const'],ID)

    def test_spoken_demo_uses_episode_spans_for_picture_and_sound(self):
        demo = self.brief['scenes'][1]
        demo['props']['treatment'] = 'basket-window'
        cues = ['horizon', 'inflation', 'result', 'interpretation']
        demo['speechSpans'] = {name:name for name in cues}
        for second, name in enumerate(cues, start=7):
            self.packet['spans'][name] = dict(start=str(second), end=str(second+1), text=name)
        plan, timeline = self.compile()
        self.assertEqual(plan['scenes'][1]['props']['speechFrames'], dict(zip(cues, [30,60,90,120])))
        sound = {e['id']:e['output_frame'] for e in timeline['events']}
        self.assertEqual(sound['scene1:chart_start'], 240)
        self.assertEqual(sound['scene1:chart_result'], 270)
        demo['speechSpans']['result'] = 'horizon'
        with self.assertRaisesRegex(ValueError, 'INVALID_BASKET_SPEECH_ORDER'):
            self.compile()

    def test_style_profile_compiles_seven_distinct_shots_and_one_hook(self):
        self.brief['styleProfile'] = 'qtc-navy-speech-cuts@1.0.0'
        scene = self.brief['scenes'][1]
        names = ['horizon','inflation','result','interpretation']
        scene['speechSpans'] = {n:n for n in names}
        for name, time in zip(names, ['6.8','7.7','9.5','10.4']):
            self.packet['spans'][name] = dict(start=time, end='12', text=name)
        plan, timeline = self.compile()
        self.assertFalse(timeline['blockers'])
        self.assertEqual(plan['scenes'][1]['props']['shotStarts'], [0,24,51,78,105,132,156])
        for compiled in plan['scenes']:
            self.assertFalse(compiled['showScenarioBadge'])
            self.assertEqual(compiled['fixedHook'], plan['scenes'][0]['headline'])
        self.packet['spans']['interpretation']['start'] = '11.9'
        with self.assertRaisesRegex(ValueError, 'INSUFFICIENT_READ_TIME'):
            self.compile()

    def test_allocation_motion_tracks_spoken_phrases(self):
        keys = ('allocate','deposit','stock','bond','property','return','risk','liquidity')
        words = 'vốn gửi cổ trái nhà lời rủi thanh'.split()
        cues = {k:dict(span='3', phrase=w) for k,w in zip(keys,words)}
        self.brief['scenes'][3]['props']['allocationCues'] = cues
        self.packet['spans']['3']['text'] = 'đầu ' + ' '.join(words)
        plan,timeline = self.compile()
        frames = plan['scenes'][3]['props']['allocationFrames']
        self.assertEqual(list(frames.values()),list(range(20,180,20)))
        events = {e['id']:e['local_frame'] for e in timeline['events']}
        self.assertEqual(events['scene3:step_one'],frames['allocate'])
        cues['bond']['phrase'] = 'thiếu'
        with self.assertRaisesRegex(ValueError,'UNBOUND_ALLOCATION_PHRASE bond'):
            self.compile()

    def test_camera_beats_survive_planning_without_shifting_cues(self):
        _, baseline = self.compile()
        beats = [dict(startFrame=0, fromZoom=1, toZoom=1.04, center=[.5,.5]),
                 dict(startFrame=60, fromZoom=1.12, toZoom=1.08, center=[.46,.50])]
        self.brief['scenes'][4]['props']['cameraBeats'] = beats
        plan, timeline = self.compile()
        self.assertEqual(plan['scenes'][4]['cameraBeats'], beats)
        self.assertEqual(timeline['events'], baseline['events'])
        for start in (0,180):
            beats[1]['startFrame'] = start
            with self.assertRaisesRegex(ValueError, 'INVALID_CAMERA_BEAT'):
                self.compile()

    def test_changed_numbers(self):
        self.brief['facts']['f'].update(principal=350,years=4,rate=.07)
        p,_=self.compile()
        self.assertEqual(p['scenes'][1]['props']['points'][-1],dict(label='Năm 4',value=267))
        self.assertEqual(p['scenes'][1]['props']['points'][0]['value'],350)

    def test_reference_intro_uses_episode_facts_and_matching_cues(self):
        opening = self.brief['scenes'][0]
        opening.update(component='intro',factId='f',props=dict(question='Sức mua còn bao nhiêu?', amountLabel='WRONG'))
        plan,timeline = self.compile()
        props = plan['scenes'][0]['props']
        self.assertEqual((props['amountLabel'],props['endLabel']),('500 triệu đồng','6 NĂM SAU'))
        self.assertEqual([e['id'] for e in timeline['events'] if e['id'].startswith('scene0:')],
                         ['scene0:cash_settle','scene0:clock_start','scene0:question'])
        opening.pop('factId')
        plan,timeline = self.compile()
        self.assertEqual(plan['scenes'][0]['component'],'presenter')
        self.assertIn('INTRO_SCENARIO_REQUIRED',timeline['blockers'][0]['reasons'])

    def test_presenter_dimensions_follow_display_orientation(self):
        from finance_v6_render import presenter_size
        for rotation, expected in [(0,(1280,720)),(90,(720,1280)),(-90,(720,1280))]:
            stream=dict(width=1920,height=1080,side_data_list=[dict(rotation=rotation)])
            with patch.object(media,'stream',return_value=stream):
                self.assertEqual(presenter_size('recording'),expected)
        with patch.object(media,'stream',return_value=dict(width=720,height=576,sample_aspect_ratio='16:15')):
            self.assertEqual(presenter_size('anamorphic'),(768,576))

    def test_late_presenter_shot_advances_with_recording(self):
        import subprocess
        from finance_v6_render import segment
        from navy_render import ffargs,run
        recording=self.root/'take.mp4'
        run('-f','lavfi','-i','color=black:s=64x96:r=30:d=2',
            '-vf',"drawbox=color=white:t=fill:enable='gte(n,45)'",recording)
        scene=dict(id='host',component='presenter',assetIds={},transition=dict(kind='cut',frames=0),
                   presenter=False,props={},source_frames=[30,60],durationFrames=30,headline=['A','B'])
        shot=segment(self.root,recording,scene,{},None,{})/'shot.mp4'
        samples=subprocess.check_output(ffargs('-i',shot,'-vf','crop=40:40:330:500,scale=1:1,format=gray',
                                             '-threads','1','-f','rawvideo','pipe:1'))
        self.assertEqual(len(samples),30)
        self.assertLess(samples[14],30)
        self.assertGreater(samples[15],220)

    def test_retime_anchor(self):
        self.brief['scenes'][1].update(endFrame=375,timeMap=[[0,0],[120,3.4],[195,6]])
        _,t=self.compile()
        event=next(e for e in t['events'] if e['id']=='scene1:chart_result')
        self.assertEqual((event['local_frame'],event['output_frame'],event['output_sample']),(120,300,480000))
        self.assertEqual(t['scenes'][2]['output_frames'][0],375)

    def test_missing_and_unverified_assets(self):
        self.brief['assets']['photo']['sha256']='wrong'
        self.brief['facts']['f']['classification']='HISTORICAL'
        p,t=self.compile()
        self.assertEqual(p['scenes'][1]['component'],'presenter')
        self.assertIn('HISTORICAL_EVIDENCE_REQUIRED',t['blockers'][0]['reasons'])
        self.assertEqual(p['scenes'][2]['component'],'presenter')
        self.assertEqual(len(t['scenes']),5)

    def test_changed_review(self):
        p,t=self.compile()
        (self.root/'edit.mp4').write_bytes(b'new revision')
        media.write_json(self.root/'plan.json',p)
        media.write_json(self.root/'timeline.json',t)
        media.write_json(self.root/'qc.json',dict(sha256=media.sha(self.root/'edit.mp4'),plan_hash=digest(p),timeline_hash=digest(t)))
        with self.assertRaisesRegex(ValueError,'STALE_REVIEW'):
            review(self.root,dict(sha256='old',verdict='READY'))

    def test_camera_and_keyword_fit(self):
        self.brief['scenes'][2]['selection']['score']=3
        self.assertEqual(self.compile()[0]['scenes'][2]['component'],'presenter')
        self.brief['scenes'][0]['props']['sourceAngle']='other'
        with self.assertRaisesRegex(ValueError,'CAMERA'):self.compile()
        self.brief['scenes'][0]['props']={'camera':{'toZoom':1.2}}
        with self.assertRaisesRegex(ValueError,'CAMERA'):self.compile()

    def test_model_has_only_scene_authority(self):
        from finance_v6_planner import managed,prepare
        context={k:self.brief[k] for k in ('assets','facts')}
        request=prepare(self.packet,context)
        self.assertNotIn(str(self.root),json.dumps(request))
        def transport(method,route,key,body=None):
            if method=='GET':return {'id':'selected-model'}
            self.assertEqual(body['model'],'selected-model')
            return dict(status='completed',output=[dict(type='message',content=[dict(type='output_text',
                        text=json.dumps({'scenes':self.brief['scenes']}))])])
        with patch.dict('os.environ',{'OPENAI_API_KEY':'test'}):
            p,t,_=managed(self.packet,context,'selected-model',True,transport)
        self.assertEqual(p['assets'],context['assets'])
        self.assertFalse(t['blockers'])
        with self.assertRaisesRegex(ValueError,'OPT_IN'):managed(self.packet,context,'selected-model',False,transport)
