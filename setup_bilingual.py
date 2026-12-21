"""Install the optional Hinglish and two-speaker models locally."""
from setup_dialogue import fetch,root

MODELS={'Hub84/faster-whisper-hinglish-prime': ('da5b871e2b709091d067e7b729515cf49a0d56cf',
                                         {'config.json': '2298e85d9c145d4b0b4c3a7a30e78f834736038e0bfb0a91d2f7517a7ae1e770',
                                          'model.bin': '0bc9c3ed2f52deb3cbd6a9f2005eb454c570b67f955404e7ee237badb9bcd6ec',
                                          'preprocessor_config.json': '7ccc62c6f2765af1f3b46c00c9b5894426835a05021c8b9c01eecb6dfb542711',
                                          'tokenizer.json': '5c1bf30c9e716e1477bedef846b01be0013daecb89e9e3ef7ab89b23c178df1b',
                                          'vocabulary.json': '697ee5a65726e46b4d294d1a243d98e1878f5d81caba17891b1c5ebab7a912a9'}),
 'dellusional/sepformer-wsj02mix-int8-onnx': ('183c54cd3d3b791a8acb7fc1defb83106865f26b',
                                              {'sepformer_int8.onnx': 'c28ef4168295b182fbf4b18b3c5743d649d39cbf7e0eee8b0e49a653f35bcb5e'})}


if __name__=='__main__':
    for repo,(revision,files) in MODELS.items():
        folder=root/repo.split('/')[1]
        folder.mkdir(parents=True,exist_ok=True)
        for name,digest in files.items():
            fetch(folder/name,name,digest,f'https://huggingface.co/{repo}/resolve/{revision}/')
        print('Verified',repo)
